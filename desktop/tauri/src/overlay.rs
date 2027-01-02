use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender};
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use serde_json::json;
use tauri::{AppHandle, Manager, PhysicalPosition, WebviewWindow};

use crate::dispatch;

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Edge {
    EdgeLeft,
    #[default]
    EdgeRight,
}

pub enum Action {
    Show(bool),
    Toggle,
    Position(Edge),
    Drag,
    Expanded(bool),
    KeyboardFocus(bool),
    Ready,
    Collapse,
}

pub fn send(app: &AppHandle, action: Action) {
    let _ = app.state::<Sender<Action>>().send(action);
}

pub fn start(app: &AppHandle, rx: Receiver<Action>) -> tauri::Result<()> {
    let window = app.get_webview_window("hud").unwrap();
    window.set_ignore_cursor_events(true)?;
    dock(&window, Edge::default(), true)?;
    window.show()?;
    std::thread::spawn(move || {
        if let Err(err) = run(&window, rx) {
            eprintln!("HUD stopped: {err}");
        }
    });
    Ok(())
}

fn dock(win: &WebviewWindow, edge: Edge, center: bool) -> tauri::Result<()> {
    let Some(monitor) = win.current_monitor()?.or(win.primary_monitor()?) else {
        return Ok(());
    };
    let work = monitor.work_area();
    let size = win.outer_size()?;
    let x = match edge {
        Edge::EdgeLeft => work.position.x,
        Edge::EdgeRight => work.position.x + work.size.width as i32 - size.width as i32,
    };
    let min_y = work.position.y;
    let range = work.size.height.saturating_sub(size.height) as i32;
    let y = if center {
        min_y + range / 2
    } else {
        win.outer_position()?.y.clamp(min_y, min_y + range)
    };
    win.set_position(PhysicalPosition::new(x, y))
}

#[derive(Debug, PartialEq)]
enum Hit {
    Grip,
    Content,
    Outside,
}

fn hit_test(inset: f64, offset_y: f64, expanded: bool) -> Hit {
    if (0.0..=40.0).contains(&inset) && (-96.0..=-72.0).contains(&offset_y) {
        return Hit::Grip;
    }
    // Only the painted card captures clicks, never the transparent glow around it.
    let (width, height) = if expanded {
        (516.0, 372.0)
    } else {
        (40.0, 196.0)
    };
    if (0.0..=width).contains(&inset) && offset_y.abs() <= height / 2.0 {
        Hit::Content
    } else {
        Hit::Outside
    }
}

#[derive(Default)]
struct Hover {
    expanded: bool,
    keyboard_focus: bool,
    pending_since: Option<Instant>,
}

impl Hover {
    fn update(&mut self, now: Instant, hit: &Hit) -> bool {
        let target = match hit {
            Hit::Outside => self.expanded && self.keyboard_focus,
            Hit::Content => true,
            Hit::Grip => self.expanded,
        };
        if target == self.expanded {
            self.pending_since = None;
            return false;
        }
        let start = self.pending_since.get_or_insert(now);
        let delay_ms = if target { 85 } else { 160 };
        if now.duration_since(*start) < Duration::from_millis(delay_ms) {
            return false;
        }
        self.pending_since = None;
        self.expanded = target;
        true
    }
}

fn notify(win: &WebviewWindow, edge: Edge, visible: bool) {
    for view in win.app_handle().webview_windows().values() {
        dispatch(view, "mode-change", json!({"mode":edge}));
        dispatch(view, "visibility", visible);
    }
}

fn run(win: &WebviewWindow, rx: Receiver<Action>) -> tauri::Result<()> {
    let mut hover = Hover::default();
    let mut edge = Edge::default();
    let mut visible = true;
    let mut ignoring = true;
    let mut drag_start = None;
    let mut last_cursor = None;
    let mut suppress = false;
    loop {
        let interval = Duration::from_millis(if visible { 16 } else { 500 });
        match rx.recv_timeout(interval) {
            Ok(action) => {
                match action {
                    Action::Toggle => visible = !visible,
                    Action::Show(value) => visible = value,
                    Action::Position(mode) => {
                        edge = mode;
                        dock(win, edge, false)?;
                    }
                    Action::Drag => {
                        drag_start = Some(Instant::now());
                        continue;
                    }
                    Action::Expanded(expanded) => {
                        hover.expanded = expanded;
                        hover.pending_since = None;
                        last_cursor = None;
                        continue;
                    }
                    Action::KeyboardFocus(enabled) => {
                        hover.keyboard_focus = enabled;
                        last_cursor = None;
                        continue;
                    }
                    Action::Ready => {
                        notify(win, edge, visible);
                        dispatch(win, "native-hover", json!({"expanded":hover.expanded}));
                        continue;
                    }
                    Action::Collapse => {}
                }
                if !visible || matches!(action, Action::Collapse) {
                    hover = Hover::default();
                    suppress = true;
                    dispatch(win, "native-hover", json!({"expanded":false}));
                }
                if visible != win.is_visible()? {
                    if visible {
                        win.show()?;
                    } else {
                        win.hide()?;
                    }
                }
                last_cursor = None;
                notify(win, edge, visible);
            }
            Err(RecvTimeoutError::Disconnected) => break,
            Err(RecvTimeoutError::Timeout) => {}
        }
        if !visible {
            continue;
        }
        // The desktop is temporarily unavailable while Windows shows its lock screen.
        let Ok(cursor) = win.cursor_position() else {
            continue;
        };
        if let Some(start) = drag_start {
            if dragging(start, cursor != last_cursor.unwrap_or(cursor)) {
                if last_cursor != Some(cursor) {
                    drag_start = Some(Instant::now());
                }
                last_cursor = Some(cursor);
                continue;
            }
            drag_start = None;
            if let Some(screen) = win.monitor_from_point(cursor.x, cursor.y)? {
                let work = screen.work_area();
                let mid = f64::from(work.position.x) + f64::from(work.size.width) / 2.0;
                edge = if cursor.x < mid {
                    Edge::EdgeLeft
                } else {
                    Edge::EdgeRight
                };
            }
            dock(win, edge, false)?;
            last_cursor = None;
            notify(win, edge, visible);
        }
        if last_cursor == Some(cursor) && hover.pending_since.is_none() {
            continue;
        }
        last_cursor = Some(cursor);
        let pos = win.outer_position()?;
        let size = win.outer_size()?;
        let scale = win.scale_factor()?;
        let x = cursor.x - f64::from(pos.x);
        let inset = if edge == Edge::EdgeLeft {
            x
        } else {
            f64::from(size.width) - x
        };
        let y = cursor.y - f64::from(pos.y) - f64::from(size.height) / 2.0;
        let hit = hit_test(inset / scale, y / scale, hover.expanded);
        let outside = hit == Hit::Outside;
        if outside != ignoring {
            win.set_ignore_cursor_events(outside)?;
            ignoring = outside;
        }
        if outside {
            suppress = false;
        }
        if !suppress && hover.update(Instant::now(), &hit) {
            dispatch(win, "native-hover", json!({"expanded":hover.expanded}));
        }
    }
    Ok(())
}

#[cfg(windows)]
fn dragging(_: Instant, _: bool) -> bool {
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
    // Windows posts the native drag command asynchronously, even before the first move.
    unsafe { GetAsyncKeyState(i32::from(VK_LBUTTON)) < 0 }
}

#[cfg(not(windows))]
fn dragging(start: Instant, moved: bool) -> bool {
    moved || start.elapsed() < Duration::from_millis(200)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn glow_passes_clicks_through_and_the_grip_stays_put() {
        for state in [true, false] {
            assert_eq!(hit_test(20.0, -84.0, state), Hit::Grip);
            assert_eq!(hit_test(530.0, 0.0, state), Hit::Outside);
        }
        assert_eq!(hit_test(500.0, 180.0, true), Hit::Content);
        assert_eq!(hit_test(500.0, 180.0, false), Hit::Outside);
    }

    #[test]
    fn leaving_the_card_while_choosing_files_waits_for_focus_release() {
        let mut hover = Hover {
            expanded: true,
            keyboard_focus: true,
            ..Default::default()
        };
        let start = Instant::now();
        let at = |ms| start + Duration::from_millis(ms);
        assert!(!hover.update(at(0), &Hit::Outside));
        assert!(!hover.update(at(1000), &Hit::Outside));
        assert!(hover.expanded);
        hover.keyboard_focus = false;
        assert!(!hover.update(at(1001), &Hit::Outside));
        assert!(hover.update(at(1161), &Hit::Outside));
        assert!(!hover.expanded);
    }

    #[test]
    fn intent_survives_a_short_leave_and_grip_does_not_expand() {
        let mut hover = Hover::default();
        let start = Instant::now();
        let at = |ms| start + Duration::from_millis(ms);
        assert!(!hover.update(at(0), &Hit::Grip));
        assert!(!hover.update(at(100), &Hit::Content));
        assert!(hover.update(at(185), &Hit::Content));
        assert!(!hover.update(at(190), &Hit::Outside));
        assert!(!hover.update(at(250), &Hit::Content));
        assert!(hover.expanded);
        assert!(!hover.update(at(310), &Hit::Outside));
        assert!(hover.update(at(470), &Hit::Outside));
        assert!(!hover.expanded);
    }
}
