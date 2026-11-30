use serde::Deserialize;
use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    App, AppHandle, Manager, Wry,
};

const MODES: [(&str, &str); 4] = [
    ("int8", "人声隔离"),
    ("focus", "声纹复核（实验）"),
    ("strong", "加强人声隔离"),
    ("fp32", "人声隔离 · FP32"),
];

pub struct TrayMenu {
    meeting: MenuItem<Wry>,
    mute: MenuItem<Wry>,
    disconnect: MenuItem<Wry>,
    monitor: MenuItem<Wry>,
    original: CheckMenuItem<Wry>,
    clean: CheckMenuItem<Wry>,
    modes: Vec<CheckMenuItem<Wry>>,
    refresh: MenuItem<Wry>,
    diagnostics: MenuItem<Wry>,
    startup: CheckMenuItem<Wry>,
    automatic: CheckMenuItem<Wry>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TrayState {
    idle: bool,
    can_start: bool,
    cable_ready: bool,
    meeting: bool,
    listening: bool,
    paused: bool,
    original: bool,
    mode: String,
    available: bool,
    startup_ready: bool,
    startup_enabled: bool,
    startup_automatic: bool,
}

impl TrayMenu {
    pub fn setup(app: &mut App) -> tauri::Result<()> {
        let item = |id, label, enabled| MenuItem::with_id(app, id, label, enabled, None::<&str>);
        let open = item("show", "打开主界面", true)?;
        let meeting = item("meeting", "开启会议降噪", false)?;
        let mute = item("mute", "暂停传声", false)?;
        let disconnect = item("disconnect", "断开会议麦克风", false)?;
        let mode_items = MODES
            .iter()
            .map(|(id, title)| {
                CheckMenuItem::with_id(app, *id, *title, false, *id == "int8", None::<&str>)
            })
            .collect::<tauri::Result<Vec<_>>>()?;
        let mode_menu = Submenu::with_items(
            app,
            "处理模式",
            true,
            &[
                &mode_items[0],
                &mode_items[1],
                &mode_items[2],
                &mode_items[3],
            ],
        )?;
        let monitor = item("monitor", "开启实时试听", false)?;
        let original = CheckMenuItem::with_id(app, "original", "原声", false, false, None::<&str>)?;
        let clean = CheckMenuItem::with_id(app, "clean", "降噪后", false, false, None::<&str>)?;
        let listening =
            Submenu::with_items(app, "耳机实时试听", true, &[&monitor, &original, &clean])?;
        let startup = CheckMenuItem::with_id(
            app,
            "startup",
            "登录 Windows 时启动 ClearMic",
            false,
            false,
            None::<&str>,
        )?;
        let automatic = CheckMenuItem::with_id(
            app,
            "automatic",
            "登录后自动开启会议降噪",
            false,
            false,
            None::<&str>,
        )?;
        let login = Submenu::with_items(app, "登录启动", true, &[&startup, &automatic])?;
        let settings = item("settings", "设备与高级设置", true)?;
        let refresh = item("refresh", "刷新音频设备", false)?;
        let diagnostics = item("diagnostics", "导出诊断", false)?;
        let advanced =
            Submenu::with_items(app, "高级", true, &[&settings, &refresh, &diagnostics])?;
        let quit = item("quit", "退出 ClearMic", true)?;
        let start_separator = PredefinedMenuItem::separator(app)?;
        let end_separator = PredefinedMenuItem::separator(app)?;
        let menu = Menu::with_items(
            app,
            &[
                &open,
                &start_separator,
                &meeting,
                &mute,
                &disconnect,
                &mode_menu,
                &listening,
                &login,
                &advanced,
                &end_separator,
                &quit,
            ],
        )?;
        let mut tray = TrayIconBuilder::with_id("clearmic")
            .tooltip("ClearMic")
            .menu(&menu)
            .show_menu_on_left_click(false)
            .on_menu_event(|app, event| match event.id.as_ref() {
                "show" => show_window(app),
                "quit" => app.exit(0),
                "settings" | "diagnostics" => {
                    show_window(app);
                    dispatch(app, event.id.as_ref());
                }
                "meeting" | "mute" | "disconnect" | "monitor" | "original" | "clean"
                | "refresh" | "int8" | "focus" | "strong" | "fp32" | "startup" | "automatic" => {
                    dispatch(app, event.id.as_ref())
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
                    show_window(tray.app_handle());
                }
            });
        if let Some(icon) = app.default_window_icon() {
            tray = tray.icon(icon.clone());
        }
        tray.build(app)?;
        app.manage(Self {
            meeting,
            mute,
            disconnect,
            monitor,
            original,
            clean,
            modes: mode_items,
            refresh,
            diagnostics,
            startup,
            automatic,
        });
        Ok(())
    }

    fn update(&self, state: TrayState) -> tauri::Result<()> {
        let active_meeting = state.available && state.meeting;
        let active_monitor = state.available && state.listening;
        self.meeting.set_text(if active_meeting {
            if state.original {
                "开启降噪"
            } else {
                "关闭降噪 · 传原声"
            }
        } else {
            "开启会议降噪"
        })?;
        self.meeting
            .set_enabled(active_meeting || state.idle && state.can_start && state.cable_ready)?;
        self.mute.set_text(if state.paused {
            "恢复传声"
        } else {
            "暂停传声"
        })?;
        self.mute.set_enabled(active_meeting)?;
        self.disconnect.set_enabled(active_meeting)?;
        self.monitor.set_text(if active_monitor {
            "停止实时试听"
        } else {
            "开启实时试听"
        })?;
        self.monitor
            .set_enabled(active_monitor || state.idle && state.can_start)?;
        self.original.set_enabled(active_monitor)?;
        self.original
            .set_checked(active_monitor && state.original)?;
        self.clean.set_enabled(active_monitor)?;
        self.clean.set_checked(active_monitor && !state.original)?;
        self.refresh.set_enabled(state.idle)?;
        self.diagnostics.set_enabled(state.available)?;
        self.startup.set_enabled(state.startup_ready)?;
        self.startup.set_checked(state.startup_enabled)?;
        self.automatic
            .set_enabled(state.startup_ready && state.startup_enabled)?;
        self.automatic.set_checked(state.startup_automatic)?;
        for (index, item) in self.modes.iter().enumerate() {
            item.set_enabled(state.idle)?;
            item.set_checked(MODES[index].0 == state.mode)?;
        }
        Ok(())
    }
}

fn dispatch(app: &AppHandle, action: &str) {
    if let Some(window) = app.get_webview_window("main") {
        if let Ok(action) = serde_json::to_string(action) {
            let _ = window.eval(format!(
                "window.dispatchEvent(new CustomEvent('clearmic-tray', {{ detail: {action} }}))"
            ));
        }
    }
}

pub fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[tauri::command]
pub fn tray_update(menu: tauri::State<'_, TrayMenu>, state: TrayState) -> Result<(), String> {
    menu.update(state).map_err(|error| error.to_string())
}
