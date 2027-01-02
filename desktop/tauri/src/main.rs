#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod engine;
mod overlay;

use serde::{Deserialize, Serialize};
use serde_json::json;
use std::sync::{mpsc, Mutex};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{
    AppHandle, Manager, RunEvent, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};

use overlay::{Action, Edge};

fn internal_path(path: &str) -> &str {
    match path.split(['?', '#']).next().unwrap_or("") {
        "/workbench" | "/stats" | "/portal" | "/chat" | "/admin" | "/organizer" | "/settings" => {
            path
        }
        _ => "/workbench",
    }
}

fn dispatch(view: &WebviewWindow, name: &str, detail: impl Serialize) {
    let detail = serde_json::to_string(&detail).unwrap();
    let _ = view.eval(format!(
        "window.dispatchEvent(new CustomEvent('tongji-hud:{name}',{{detail:{detail}}}));"
    ));
}

fn reveal_main(app: &AppHandle) -> tauri::Result<WebviewWindow> {
    overlay::send(app, Action::Collapse);
    let win = app.get_webview_window("main").unwrap();
    win.show()?;
    win.unminimize()?;
    win.set_focus()?;
    Ok(win)
}

fn navigate(app: &AppHandle, path: &str) -> tauri::Result<()> {
    dispatch(&reveal_main(app)?, "navigate", internal_path(path));
    Ok(())
}

fn open_external(url: &Url) {
    if !matches!(url.scheme(), "https" | "http") {
        return;
    }
    #[cfg(windows)]
    {
        use std::ptr::{null, null_mut};
        use windows_sys::Win32::UI::Shell::ShellExecuteW;
        use windows_sys::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;
        let address: Vec<u16> = url.as_str().encode_utf16().chain([0]).collect();
        // ShellExecuteW opens the URL directly, without passing its parameters through cmd.
        unsafe {
            ShellExecuteW(
                null_mut(),
                null(),
                address.as_ptr(),
                null(),
                null(),
                SW_SHOWNORMAL,
            );
        }
    }
    #[cfg(not(windows))]
    {
        let client = if cfg!(target_os = "macos") {
            "open"
        } else {
            "xdg-open"
        };
        let _ = std::process::Command::new(client).arg(url.as_str()).spawn();
    }
}

#[derive(Deserialize)]
#[serde(
    tag = "action",
    rename_all = "camelCase",
    rename_all_fields = "camelCase"
)]
enum HudMessage {
    OpenRoute {
        path: String,
    },
    OpenExternal {
        url: Url,
    },
    OpenTongjiAuth,
    OpenQuickAsk {
        question: String,
        context_label: String,
    },
    BridgeReady,
    AuthSucceeded,
    ToggleHud,
    SetHudVisible {
        visible: bool,
    },
    SetMode {
        mode: Edge,
    },
    StartOverlayDrag,
    StartWindowDrag,
    ToggleWindowZoom,
    SetKeyboardFocus {
        enabled: bool,
    },
    HudHoverChanged {
        expanded: bool,
    },
    Resize,
}

#[tauri::command]
fn hud_message(app: AppHandle, window: WebviewWindow, payload: HudMessage) -> tauri::Result<()> {
    match payload {
        HudMessage::OpenRoute { path } => navigate(&app, &path)?,
        HudMessage::OpenExternal { url } => open_external(&url),
        HudMessage::OpenTongjiAuth => dispatch(&reveal_main(&app)?, "open-auth", ()),
        HudMessage::OpenQuickAsk {
            question,
            context_label,
        } => {
            dispatch(
                &reveal_main(&app)?,
                "open-quick-ask",
                json!({"question":question,"contextLabel":context_label}),
            );
        }
        HudMessage::BridgeReady => overlay::send(&app, Action::Ready),
        HudMessage::AuthSucceeded => {
            if let Some(hud) = app.get_webview_window("hud") {
                dispatch(&hud, "auth-succeeded", json!({"nativeSync":true}));
            }
        }
        HudMessage::ToggleHud => overlay::send(&app, Action::Toggle),
        HudMessage::SetHudVisible { visible } => overlay::send(&app, Action::Show(visible)),
        HudMessage::SetMode { mode } => overlay::send(&app, Action::Position(mode)),
        HudMessage::StartOverlayDrag => {
            overlay::send(&app, Action::Drag);
            window.start_dragging()?;
        }
        HudMessage::StartWindowDrag => window.start_dragging()?,
        HudMessage::ToggleWindowZoom => {
            if window.is_maximized()? {
                window.unmaximize()?;
            } else {
                window.maximize()?;
            }
        }
        HudMessage::SetKeyboardFocus { enabled } => {
            overlay::send(&app, Action::KeyboardFocus(enabled));
            window.set_focusable(enabled)?;
            if enabled {
                window.set_focus()?;
            }
        }
        HudMessage::HudHoverChanged { expanded } => overlay::send(&app, Action::Expanded(expanded)),
        HudMessage::Resize => {}
    }
    Ok(())
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let item = |id, title| MenuItem::with_id(app, id, title, true, None::<&str>);
    let open = item("open", "打开工作台")?;
    let settings = item("settings", "设置")?;
    let toggle = item("toggle", "显示或隐藏浮窗")?;
    let separator = PredefinedMenuItem::separator(app)?;
    let quit = item("quit", "退出同济校园 HUD")?;
    let menu = Menu::with_items(app, &[&open, &settings, &toggle, &separator, &quit])?;
    let mut builder = TrayIconBuilder::with_id("tongji-hud-tray")
        .tooltip("同济校园 HUD")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => {
                let _ = navigate(app, "/workbench");
            }
            "settings" => {
                let _ = navigate(app, "/settings");
            }
            "toggle" => overlay::send(app, Action::Toggle),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let _ = reveal_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
}

fn create_windows(app: &AppHandle, port: u16) -> tauri::Result<()> {
    for mut cfg in app.config().app.windows.clone() {
        let WebviewUrl::External(url) = &mut cfg.url else {
            unreachable!()
        };
        url.set_port(Some(port)).unwrap();
        let origin = url.origin();
        WebviewWindowBuilder::from_config(app, &cfg)?
            .initialization_script("window.__TONGJI_HUD_DESKTOP__ = true;")
            .on_navigation(move |url| {
                if url.origin() == origin {
                    return true;
                }
                open_external(url);
                false
            })
            .on_new_window(|url, _| {
                open_external(&url);
                NewWindowResponse::Deny
            })
            .build()?;
    }
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let port = engine::port();
            let engine = engine::Engine::ensure(
                port,
                &app.path().resource_dir()?,
                &app.path().app_data_dir()?,
            );
            #[cfg(windows)]
            if let Err(error) = &engine {
                use windows_sys::Win32::UI::WindowsAndMessaging::{MessageBoxW, MB_ICONERROR};
                let text: Vec<u16> = error.to_string().encode_utf16().chain([0]).collect();
                unsafe {
                    MessageBoxW(
                        std::ptr::null_mut(),
                        text.as_ptr(),
                        windows_sys::w!("同济校园 HUD"),
                        MB_ICONERROR,
                    );
                }
            }
            let engine = engine?;
            let (tx, rx) = mpsc::channel();
            app.manage(tx);
            create_windows(app.handle(), port)?;
            overlay::start(app.handle(), rx)?;
            setup_tray(app.handle())?;
            app.manage(Mutex::new(engine));
            Ok(())
        })
        .on_window_event(|win, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                if win.label() == "hud" {
                    overlay::send(win.app_handle(), Action::Show(false));
                } else {
                    let _ = win.hide();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![hud_message])
        .build(tauri::generate_context!())
        .expect("failed to initialize Tongji HUD")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                app.state::<Mutex<engine::Engine>>().lock().unwrap().stop();
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn navigation_preserves_the_target_but_never_replaces_the_app_origin() {
        for path in [
            "/workbench?course=20&week=next",
            "/settings",
            "/portal?tab=life",
            "/stats#week",
        ] {
            assert_eq!(internal_path(path), path);
        }
        for path in [
            "https://example.com",
            "//malicious.com/",
            "/unknown",
            "/hud",
        ] {
            assert_eq!(internal_path(path), "/workbench");
        }
    }

    #[test]
    fn workbench_and_hud_let_webview2_deliver_file_drops_to_the_dom() {
        let config: tauri::Config =
            serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        for label in ["main", "hud"] {
            let window = config
                .app
                .windows
                .iter()
                .find(|w| w.label == label)
                .unwrap();
            assert!(!window.drag_drop_enabled, "{label} intercepts file drops");
        }
    }

    #[test]
    fn vue_bridge_accepts_the_native_wire_format() {
        for payload in [
            json!({"action":"bridgeReady"}),
            json!({"action":"setHudVisible","visible":true}),
            json!({"action":"openQuickAsk","question":"选课","contextLabel":"校园公告"}),
            json!({"action":"setMode","mode":"edge-left"}),
            json!({"action":"openExternal","url":"https://canvas.tongji.edu.cn/"}),
            json!({"action":"hudHoverChanged","expanded":true}),
            json!({"action":"hudHoverChanged","expanded":false}),
        ] {
            serde_json::from_value::<HudMessage>(payload).unwrap();
        }
    }
}
