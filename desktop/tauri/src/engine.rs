use std::env;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::time::{Duration, Instant};

pub fn port() -> u16 {
    parse_port(env::var("TONGJI_HUD_PORT").ok().as_deref())
}

fn parse_port(raw: Option<&str>) -> u16 {
    raw.and_then(|s| s.trim().parse().ok())
        .filter(|&port| port >= 1024)
        .unwrap_or(8765)
}

fn healthy(port: u16) -> bool {
    let timeout = Duration::from_millis(800);
    let addr = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, timeout) else {
        return false;
    };
    let mut response = String::new();
    let exchange = stream
        .set_read_timeout(Some(timeout))
        .and_then(|_| stream.set_write_timeout(Some(timeout)))
        .and_then(|_| {
            stream.write_all(
                format!("GET /api/v1/health HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\r\n")
                    .as_bytes(),
            )
        })
        .and_then(|_| stream.read_to_string(&mut response));
    exchange.is_ok() && health_ok(&response)
}

fn health_ok(response: &str) -> bool {
    let Some((head, body)) = response.split_once("\r\n\r\n") else {
        return false;
    };
    head.split_whitespace().nth(1) == Some("200")
        && serde_json::from_str::<serde_json::Value>(body).is_ok_and(|b| b["status"] == "ok")
}

struct Runtime {
    python: PathBuf,
    backend: PathBuf,
    frontend: PathBuf,
    browsers: Option<PathBuf>,
}

impl Runtime {
    fn locate(resources: &Path) -> io::Result<Self> {
        let runtime = resources.join("runtime");
        if runtime.is_dir() {
            return Ok(Self {
                python: runtime.join("python/python.exe"),
                backend: runtime.join("backend"),
                frontend: resources.join("frontend"),
                browsers: Some(runtime.join("browsers")),
            });
        }
        let repo = env::var_os("TONGJI_HUD_REPO").map(PathBuf::from);
        #[cfg(debug_assertions)]
        let repo = repo.or_else(|| Some(Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")));
        let repo = repo
            .ok_or_else(|| io::Error::other("找不到 runtime 目录，请重新安装完整的校园助手。"))?;
        let backend = repo.join("backend");
        Ok(Self {
            python: backend.join(if cfg!(windows) {
                ".venv/Scripts/python.exe"
            } else {
                ".venv/bin/python"
            }),
            backend,
            frontend: repo.join("frontend/dist"),
            browsers: None,
        })
    }

    fn command(&self, db: &Path, log: &File) -> io::Result<Command> {
        let mut cmd = Command::new(&self.python);
        cmd.current_dir(&self.backend)
            .env(
                "DATABASE_URL",
                format!("sqlite+pysqlite:///{}", db.display()),
            )
            .env("FRONTEND_DIST_DIR", &self.frontend)
            .env("PYTHONUTF8", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .env("PYTHONPATH", self.backend.join("vendor"))
            .stdout(log.try_clone()?)
            .stderr(log.try_clone()?);
        if let Some(browsers) = &self.browsers {
            cmd.env("PLAYWRIGHT_BROWSERS_PATH", browsers)
                .env("TONGJI_BROWSER", "chromium");
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        Ok(cmd)
    }
}

pub struct Engine(Option<Child>);

impl Engine {
    pub fn ensure(port: u16, resources: &Path, data: &Path) -> io::Result<Self> {
        if healthy(port) {
            return Ok(Self(None));
        }
        let runtime = Runtime::locate(resources)?;
        if !runtime.frontend.join("index.html").is_file() || !runtime.python.is_file() {
            return Err(io::Error::other(
                "找不到校园助手运行环境。请检查安装包或完成前端构建和后端依赖安装。",
            ));
        }
        fs::create_dir_all(data)?;
        let db = env::var_os("TONGJI_HUD_DB")
            .map(PathBuf::from)
            .unwrap_or_else(|| data.join("campus_hud.db"));
        if let Some(parent) = db.parent() {
            fs::create_dir_all(parent)?;
        }
        let log_path = data.join("engine.log");
        let log = File::create(&log_path)?;
        let failure = || {
            io::Error::other(format!(
                "校园助手本地服务启动失败，请查看 {}",
                log_path.display()
            ))
        };
        for args in [
            &["-m", "alembic", "upgrade", "head"][..],
            &["-m", "app.cli", "seed"],
        ] {
            let status = runtime.command(&db, &log)?.args(args).status()?;
            if !status.success() {
                return Err(failure());
            }
        }
        let child = runtime
            .command(&db, &log)?
            .args([
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                &port.to_string(),
            ])
            .spawn()?;
        let mut engine = Self(Some(child));
        let deadline = Instant::now() + Duration::from_secs(25);
        while Instant::now() < deadline {
            if engine.0.as_mut().unwrap().try_wait()?.is_some() {
                return Err(failure());
            }
            if healthy(port) {
                return Ok(engine);
            }
            std::thread::sleep(Duration::from_millis(150));
        }
        Err(failure())
    }

    pub fn stop(&mut self) {
        if let Some(mut process) = self.0.take() {
            let _ = process.kill();
            let _ = process.wait();
        }
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        self.stop();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validate_health_and_port() {
        assert!(health_ok("HTTP/1.1 200 OK\r\n\r\n{\"status\":\"ok\"}"));
        assert!(!health_ok(
            "HTTP/1.1 200 OK\r\n\r\n{\"status\":\"degraded\"}"
        ));
        assert!(!health_ok("HTTP/1.1 503 ERROR\r\n\r\n{\"status\":\"ok\"}"));
        assert_eq!(parse_port(Some("18765")), 18765);
        assert_eq!(parse_port(Some("80")), 8765);
        assert_eq!(parse_port(Some("bad")), 8765);
    }

    #[test]
    fn never_stops_a_reused_backend() {
        use std::net::TcpListener;
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = std::thread::spawn(move || {
            for _ in 0..2 {
                let (mut client, _) = listener.accept().unwrap();
                let mut request = [0; 512];
                let n = client.read(&mut request).unwrap();
                assert!(request[..n].starts_with(b"GET /api/v1/health "));
                client
                    .write_all(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n{\"status\":\"ok\"}")
                    .unwrap();
            }
        });
        let mut engine = Engine::ensure(port, Path::new("."), Path::new(".")).unwrap();
        engine.stop();
        assert!(healthy(port));
        server.join().unwrap();
    }
}
