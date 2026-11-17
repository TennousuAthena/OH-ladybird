#[cfg(not(all(target_env = "ohos", target_arch = "aarch64", target_pointer_width = "64")))]
compile_error!("The Rust probe must use the arm64 OHOS target");

#[unsafe(no_mangle)]
pub extern "C" fn ohos_rust_probe() -> u32 {
    let text = String::from("鸿蒙 Rust probe");
    text.chars().count() as u32
}
