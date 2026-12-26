fn main() {
    let manifest = tauri_build::AppManifest::new().commands(&["hud_message"]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("failed to prepare Tongji HUD resources");
}
