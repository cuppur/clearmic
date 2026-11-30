use crate::engine::{Engine, EngineCommand};
use crate::tray;
use serde_json::Value;
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager};
use tauri_plugin_dialog::DialogExt;

#[derive(Clone, Copy)]
pub struct Launch {
    pub from_login: bool,
    automatic: bool,
}

impl Launch {
    pub fn from_args(args: impl IntoIterator<Item = String>) -> Self {
        let mut launch = Self {
            from_login: false,
            automatic: false,
        };
        for arg in args {
            match arg.as_str() {
                "--login-start" => launch.from_login = true,
                "--auto-meeting" => launch.automatic = true,
                _ => {}
            }
        }
        launch
    }
}

#[derive(Default)]
pub struct LoginAttempt {
    claimed: AtomicBool,
    cancelled: AtomicBool,
}

impl LoginAttempt {
    pub fn cancel(&self) {
        self.cancelled.store(true, Ordering::Release);
    }
}

pub fn run_once(app: &AppHandle, launch: Launch) {
    if !launch.from_login
        || !launch.automatic
        || app
            .state::<LoginAttempt>()
            .claimed
            .swap(true, Ordering::AcqRel)
    {
        return;
    }
    let app = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let attempt = app.state::<LoginAttempt>();
        let service = app.state::<Arc<Mutex<Engine>>>();
        if let Err(message) = open_meeting(service.inner(), &attempt) {
            if !attempt.cancelled.load(Ordering::Acquire) {
                tray::show_window(&app);
                app.dialog()
                    .message(message)
                    .title("登录后未开启会议降噪")
                    .show(|_| {});
            }
        }
    });
}

fn enabled(settings: &Value) -> bool {
    settings["enabled"].as_bool() == Some(true)
        && settings["automatic"].as_bool() == Some(true)
        && settings["current"].as_bool() == Some(true)
}

fn preferred_input(status: &Value) -> Option<u32> {
    let inputs = status["inventory"]["inputs"].as_array()?;
    let selected = inputs
        .iter()
        .find(|input| input["preferred"].as_bool() == Some(true))
        .or_else(|| inputs.first())?;
    selected["id"]
        .as_u64()
        .and_then(|id| u32::try_from(id).ok())
}

fn open_meeting(service: &Mutex<Engine>, attempt: &LoginAttempt) -> Result<(), String> {
    let deadline = Instant::now() + Duration::from_secs(30);
    let mut last_error = "请确认实体麦克风和 VB-CABLE 均已连接。".to_string();
    while Instant::now() < deadline && !attempt.cancelled.load(Ordering::Acquire) {
        {
            let mut engine = service.lock().map_err(|_| "音频引擎锁不可用。")?;
            if !enabled(&engine.request(EngineCommand::StartupGet)?) {
                return Ok(());
            }
            let status = engine.request(EngineCommand::Status)?;
            if status["session"].as_str() != Some("idle") || !status["job"].is_null() {
                // Respect a session or recording the user already started.
                return Ok(());
            }
            if status["profilePresent"].as_bool() != Some(true) {
                return Err("请先在「我的声音」录入或导入本人声音，再手动开启会议降噪。".into());
            }
            match engine.request(EngineCommand::Refresh) {
                Ok(status) => {
                    if let Some(input_id) = preferred_input(&status)
                        .filter(|_| status["inventory"]["cablePresent"].as_bool() == Some(true))
                    {
                        match engine.request(EngineCommand::StartConference {
                            input_id,
                            mode: "int8".into(),
                            buffer: 80,
                        }) {
                            Ok(_) => break,
                            Err(error) => last_error = error,
                        }
                    }
                }
                Err(error) => last_error = error,
            }
        }
        thread::sleep(Duration::from_secs(2));
    }

    if attempt.cancelled.load(Ordering::Acquire) {
        return Ok(());
    }
    let stream_deadline = Instant::now() + Duration::from_secs(8);
    while !attempt.cancelled.load(Ordering::Acquire) {
        let status = service
            .lock()
            .map_err(|_| "音频引擎锁不可用。")?
            .request(EngineCommand::Status)?;
        if status["session"] == "monitoring" && status["kind"] == "conference" {
            return Ok(());
        }
        if status["session"] != "starting" || Instant::now() >= stream_deadline {
            if status["session"] == "starting" {
                let _ = service
                    .lock()
                    .map_err(|_| "音频引擎锁不可用。")?
                    .request(EngineCommand::StopMonitor);
                return Err("会议麦克风连接超时，请手动重试。".into());
            }
            return Err(status["error"].as_str().unwrap_or(&last_error).to_string());
        }
        thread::sleep(Duration::from_millis(250));
    }
    Ok(())
}
