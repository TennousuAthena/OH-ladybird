extern crate self as ak;

#[path = "source/Libraries/LibGC/Rust/src/pool.rs"]
mod pool;

pub fn release_unused_allocator_memory() {
    unreachable!("allocator release is outside this configuration test");
}

fn main() {
    let initial = std::env::args().nth(1).unwrap();
    let explicit = initial != "unset" && initial != "invalid";
    let expected = if explicit {
        initial.parse::<usize>().unwrap().clamp(1, 64)
    } else {
        std::thread::available_parallelism().map_or(1, usize::from).min(8)
    };
    let mut from_env = !explicit;
    assert_eq!(pool::ohos_gc_marker_config(&mut from_env), expected);
    assert_eq!(from_env, explicit);
    unsafe { std::env::set_var("LIBGC_MARKER_THREADS", "37") };
    assert_eq!(pool::thread_count(), expected);
    assert_eq!(pool::ohos_gc_marker_config(&mut from_env), expected);
    assert_eq!(from_env, explicit);
    if initial == "2" {
        assert_eq!(pool::Pool::the().unwrap().helper_count(), 1);
    }
    println!("host initial={initial} cached={expected} environment={explicit}");
}
