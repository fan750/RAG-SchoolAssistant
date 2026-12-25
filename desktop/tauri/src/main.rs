//! Cross-platform Tauri v2 desktop host for Tongji Campus HUD.
//!
//! Manages the dual-window desktop shell (`main` workbench and floating `hud` overlay),
//! system tray actions, allowlisted route navigation, and loopback health checks against
//! the local FastAPI backend sidecar.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{IpAddr, Ipv4Addr, SocketAddr, TcpStream};
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager};

const MAIN_WINDOW_LABEL: &str = "main";
const HUD_WINDOW_LABEL: &str = "hud";
const DEFAULT_BACKEND_PORT: u16 = 8765;
const HEALTH_PATH: &str = "/api/v1/health";
const HEALTH_IO_TIMEOUT: Duration = Duration::from_millis(800);

const ALLOWED_APP_ROUTES: &[&str] = &[
    "/workbench",
    "/stats",
    "/hud",
    "/portal",
    "/chat",
    "/admin",
    "/organizer",
];

/// Health status snapshot returned by the loopback FastAPI sidecar probe.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct BackendHealthStatus {
    pub healthy: bool,
    pub port: u16,
    pub base_url: String,
    pub detail: String,
}

fn parse_backend_port(raw: Option<&str>) -> u16 {
    raw.and_then(|val| val.trim().parse::<u16>().ok())
        .filter(|&port| port >= 1024)
        .unwrap_or(DEFAULT_BACKEND_PORT)
}

fn resolve_backend_port() -> u16 {
    let raw = std::env::var("TONGJI_HUD_PORT").ok();
    parse_backend_port(raw.as_deref())
}

fn sanitize_app_route(route: Option<&str>) -> String {
    let Some(candidate) = route.map(str::trim) else {
        return "/workbench".to_string();
    };
    if ALLOWED_APP_ROUTES.contains(&candidate) {
        candidate.to_string()
    } else {
        "/workbench".to_string()
    }
}

fn is_http_200_health_response(response: &str) -> bool {
    let first_line = response.lines().next().unwrap_or_default();
    let status_ok =
        first_line.starts_with("HTTP/1.1 200") || first_line.starts_with("HTTP/1.0 200");
    status_ok && response.contains("\"status\"")
}

/// Probes `http://127.0.0.1:<port>/api/v1/health` over a bounded loopback TCP socket.
pub fn probe_local_backend(port: u16) -> BackendHealthStatus {
    let base_url = format!("http://127.0.0.1:{port}");
    let addr = SocketAddr::new(IpAddr::V4(Ipv4Addr::LOCALHOST), port);

    let mut stream = match TcpStream::connect_timeout(&addr, HEALTH_IO_TIMEOUT) {
        Ok(conn) => conn,
        Err(err) => {
            return BackendHealthStatus {
                healthy: false,
                port,
                base_url,
                detail: format!("local FastAPI sidecar unreachable: {err}"),
            };
        }
    };

    let _ = stream.set_read_timeout(Some(HEALTH_IO_TIMEOUT));
    let _ = stream.set_write_timeout(Some(HEALTH_IO_TIMEOUT));

    let request = format!(
        "GET {HEALTH_PATH} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAccept: application/json\r\nConnection: close\r\n\r\n"
    );
    if let Err(err) = stream.write_all(request.as_bytes()) {
        return BackendHealthStatus {
            healthy: false,
            port,
            base_url,
            detail: format!("failed to write health request: {err}"),
        };
    }

    let mut buffer = [0u8; 2048];
    let bytes_read = match stream.read(&mut buffer) {
        Ok(n) => n,
        Err(err) => {
            return BackendHealthStatus {
                healthy: false,
                port,
                base_url,
                detail: format!("failed to read health response: {err}"),
            };
        }
    };

    let response_text = String::from_utf8_lossy(&buffer[..bytes_read]);
    if is_http_200_health_response(&response_text) {
        BackendHealthStatus {
            healthy: true,
            port,
            base_url,
            detail: "ok".to_string(),
        }
    } else {
        BackendHealthStatus {
            healthy: false,
            port,
            base_url,
            detail: "backend returned non-200 health status".to_string(),
        }
    }
}

/// Polls the loopback FastAPI sidecar until healthy or until `max_wait` elapses.
pub fn wait_for_local_backend(port: u16, max_wait: Duration) -> BackendHealthStatus {
    let deadline = Instant::now() + max_wait;
    let poll_interval = Duration::from_millis(250);
    loop {
        let status = probe_local_backend(port);
        if status.healthy || Instant::now() >= deadline {
            return status;
        }
        std::thread::sleep(poll_interval);
    }
}

fn toggle_hud_window(app: &AppHandle) -> Result<bool, String> {
    let window = app
        .get_webview_window(HUD_WINDOW_LABEL)
        .ok_or_else(|| "HUD overlay window is not registered".to_string())?;
    let visible = window.is_visible().map_err(|err| err.to_string())?;
    if visible {
        window.hide().map_err(|err| err.to_string())?;
        Ok(false)
    } else {
        window.show().map_err(|err| err.to_string())?;
        Ok(true)
    }
}

fn navigate_main_window(app: &AppHandle, route: &str) -> Result<(), String> {
    let safe_route = sanitize_app_route(Some(route));
    let window = app
        .get_webview_window(MAIN_WINDOW_LABEL)
        .ok_or_else(|| "Main workbench window is not registered".to_string())?;
    window.show().map_err(|err| err.to_string())?;
    let _ = window.unminimize();
    window.set_focus().map_err(|err| err.to_string())?;
    window
        .emit("tongji-hud:navigate", &safe_route)
        .map_err(|err| err.to_string())
}

#[tauri::command]
fn toggle_hud(app: AppHandle) -> Result<bool, String> {
    toggle_hud_window(&app)
}

#[tauri::command]
fn open_workbench(app: AppHandle, route: Option<String>) -> Result<(), String> {
    let target = sanitize_app_route(route.as_deref());
    navigate_main_window(&app, &target)
}

#[tauri::command]
fn open_stats(app: AppHandle) -> Result<(), String> {
    navigate_main_window(&app, "/stats")
}

#[tauri::command]
fn check_backend_health(port: Option<u16>) -> BackendHealthStatus {
    let target_port = port
        .filter(|&p| p >= 1024)
        .unwrap_or_else(resolve_backend_port);
    probe_local_backend(target_port)
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let item_workbench =
        MenuItem::with_id(app, "open_workbench", "打开同济工作台", true, None::<&str>)?;
    let item_stats = MenuItem::with_id(app, "open_stats", "学业与校园统计", true, None::<&str>)?;
    let item_toggle_hud =
        MenuItem::with_id(app, "toggle_hud", "显示或隐藏悬浮 HUD", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let item_quit = MenuItem::with_id(app, "quit", "退出同济校园 HUD", true, None::<&str>)?;

    let menu = Menu::with_items(
        app,
        &[
            &item_workbench,
            &item_stats,
            &item_toggle_hud,
            &separator,
            &item_quit,
        ],
    )?;

    let mut builder = TrayIconBuilder::with_id("tongji-hud-tray")
        .tooltip("同济校园 HUD")
        .menu(&menu)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open_workbench" => {
                let _ = navigate_main_window(app, "/workbench");
            }
            "open_stats" => {
                let _ = navigate_main_window(app, "/stats");
            }
            "toggle_hud" => {
                let _ = toggle_hud_window(app);
            }
            "quit" => {
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let _ = toggle_hud_window(tray.app_handle());
            }
        });

    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }

    builder.build(app)?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            setup_tray(app.handle())?;
            let port = resolve_backend_port();
            let health = wait_for_local_backend(port, Duration::from_secs(2));
            let _ = app.emit("tongji-hud:backend-health", &health);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            toggle_hud,
            open_workbench,
            open_stats,
            check_backend_health
        ])
        .run(tauri::generate_context!())
        .expect("failed to launch Tongji HUD Tauri desktop host");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sanitize_app_route_allows_known_routes_and_blocks_external_paths() {
        assert_eq!(sanitize_app_route(Some("/workbench")), "/workbench");
        assert_eq!(sanitize_app_route(Some("/stats")), "/stats");
        assert_eq!(sanitize_app_route(Some("/hud")), "/hud");
        assert_eq!(
            sanitize_app_route(Some("https://evil.example")),
            "/workbench"
        );
        assert_eq!(sanitize_app_route(Some("../../etc/passwd")), "/workbench");
        assert_eq!(sanitize_app_route(None), "/workbench");
    }

    #[test]
    fn parse_backend_port_validates_user_range() {
        assert_eq!(parse_backend_port(Some("8765")), 8765);
        assert_eq!(parse_backend_port(Some("8000")), 8000);
        assert_eq!(parse_backend_port(Some("80")), DEFAULT_BACKEND_PORT);
        assert_eq!(parse_backend_port(Some("invalid")), DEFAULT_BACKEND_PORT);
        assert_eq!(parse_backend_port(None), DEFAULT_BACKEND_PORT);
    }

    #[test]
    fn health_response_parser_checks_status_line_and_payload() {
        let ok_resp =
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"status\":\"ok\"}";
        let err_resp = "HTTP/1.1 503 Service Unavailable\r\n\r\n{\"status\":\"down\"}";
        assert!(is_http_200_health_response(ok_resp));
        assert!(!is_http_200_health_response(err_resp));
    }
}
