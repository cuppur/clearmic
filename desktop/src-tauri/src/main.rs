#![windows_subsystem = "windows"]

mod engine;
mod login;
mod tray;

use engine::{Engine, EngineCommand};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Manager, RunEvent, State, WindowEvent};
use tauri_plugin_dialog::DialogExt;

#[tauri::command]
async fn audio_engine(
    engine: State<'_, Arc<Mutex<Engine>>>,
    app: AppHandle,
    mut command: EngineCommand,
) -> Result<serde_json::Value, String> {
    let engine = Arc::clone(engine.inner());
    tauri::async_runtime::spawn_blocking(move || {
        if let EngineCommand::VoiceImport { path } | EngineCommand::ComparisonImport { path, .. } =
            &mut command
        {
            let picker = app.dialog().file().add_filter("WAV 音频", &["wav"]);
            let picker = match app.get_webview_window("main") {
                Some(window) => picker.set_parent(&window),
                None => picker,
            };
            let Some(selected) = picker.blocking_pick_file() else {
                return Ok(serde_json::Value::Null);
            };
            *path = selected
                .into_path()
                .map_err(|err| err.to_string())?
                .to_string_lossy()
                .into_owned();
        }
        engine
            .lock()
            .map_err(|_| "音频引擎锁不可用。")?
            .request(command)
    })
    .await
    .map_err(|_| "音频服务任务意外终止。".to_string())?
}

fn main() {
    let launch = login::Launch::from_args(std::env::args().skip(1));
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            let launch = login::Launch::from_args(args.into_iter().skip(1));
            if launch.from_login {
                login::run_once(app, launch);
            } else {
                tray::show_window(app);
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(Arc::new(Mutex::new(Engine::default())))
        .manage(login::LoginAttempt::default())
        .setup(move |app| {
            tray::TrayMenu::setup(app)?;
            if launch.from_login {
                login::run_once(app.handle(), launch);
            } else if let Some(window) = app.get_webview_window("main") {
                window.show()?;
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.app_handle().tray_by_id("clearmic").is_some() && window.hide().is_ok() {
                    api.prevent_close();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![audio_engine, tray::tray_update])
        .build(tauri::generate_context!())
        .expect("ClearMic desktop failed to start")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                app.state::<login::LoginAttempt>().cancel();
                let state = app.state::<Arc<Mutex<Engine>>>();
                if let Ok(mut engine) = state.lock() {
                    engine.shutdown();
                };
            }
        });
}
