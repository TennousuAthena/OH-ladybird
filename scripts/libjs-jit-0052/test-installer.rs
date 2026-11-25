#![allow(dead_code)]
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::SeqCst};

static GRANT: AtomicBool = AtomicBool::new(true);
static CHECKS: AtomicUsize = AtomicUsize::new(0);
static MAPS: AtomicUsize = AtomicUsize::new(0);
static RELEASES: AtomicUsize = AtomicUsize::new(0);
static FAIL_MAP: AtomicUsize = AtomicUsize::new(0);
static FAIL_PROTECT: AtomicUsize = AtomicUsize::new(0);

#[unsafe(no_mangle)]
extern "C" fn js_ohos_install_allowed() -> bool {
    CHECKS.fetch_add(1, SeqCst);
    GRANT.load(SeqCst)
}

#[unsafe(no_mangle)]
extern "C" fn __clear_cache(_: *mut u8, _: *mut u8) {}

mod calls {
    use super::{FAIL_MAP, FAIL_PROTECT, MAPS, RELEASES, SeqCst};
    pub use libc::*;
    pub unsafe fn mmap(
        addr: *mut c_void,
        size: usize,
        prot: c_int,
        flags: c_int,
        fd: c_int,
        off: off_t,
    ) -> *mut c_void {
        assert_eq!(prot, PROT_READ | PROT_WRITE);
        let attempt = MAPS.fetch_add(1, SeqCst) + 1;
        let size = if attempt == FAIL_MAP.load(SeqCst) {
            0
        } else {
            size
        };
        unsafe { libc::mmap(addr, size, prot, flags, fd, off) }
    }
    pub unsafe fn mprotect(addr: *mut c_void, size: usize, prot: c_int) -> c_int {
        assert_eq!(prot, PROT_READ | PROT_EXEC);
        let addr = if MAPS.load(SeqCst) == FAIL_PROTECT.load(SeqCst) {
            unsafe { addr.byte_add(1) }
        } else {
            addr
        };
        unsafe { libc::mprotect(addr, size, prot) }
    }
    pub unsafe fn munmap(addr: *mut c_void, size: usize) -> c_int {
        let result = unsafe { libc::munmap(addr, size) };
        assert_eq!(result, 0);
        RELEASES.fetch_add(1, SeqCst);
        result
    }
}

mod jit {
    pub mod code {
        pub type EntryTrampoline = unsafe extern "C" fn();
    }
    pub mod executable_memory {
        use crate::calls as libc;
        include!("allocator.rs");
    }
}
#[path = "options.rs"]
mod options;

fn main() {
    use jit::executable_memory::{ExecutableMemory, js_ohos_prepare_jit};
    let scenario = std::env::args().nth(1).unwrap();
    assert!(!options::Options::from_environment().enabled);
    assert_eq!(CHECKS.load(SeqCst), 0);
    match scenario.as_str() {
        "disabled" => {
            assert_eq!(MAPS.load(SeqCst), 0);
            return;
        }
        "denied" => {
            GRANT.store(false, SeqCst);
            assert_eq!(js_ohos_prepare_jit(), libc::EACCES);
            assert_eq!(MAPS.load(SeqCst), 0);
        }
        "mmap" | "protect" => {
            let protect = scenario == "protect";
            (if protect { &FAIL_PROTECT } else { &FAIL_MAP }).store(1, SeqCst);
            assert_eq!(js_ohos_prepare_jit(), libc::EINVAL);
            assert_eq!(RELEASES.load(SeqCst), usize::from(protect));
        }
        "success" | "rollback" => {
            assert_eq!(js_ohos_prepare_jit(), 0);
            assert!(options::Options::from_environment().enabled);
            if scenario == "rollback" {
                FAIL_PROTECT.store(3, SeqCst);
            }
            let pages = ExecutableMemory::allocate(
                &Default::default(),
                &[&[1, 2], &[3]],
                &["one", "two"],
                false,
            );
            if scenario == "success" {
                assert_eq!(pages.len(), 2);
                assert_eq!(
                    unsafe { std::slice::from_raw_parts(pages[0].address(), pages[0].size()) },
                    &[1, 2]
                );
                GRANT.store(false, SeqCst);
            } else {
                assert!(pages.is_empty());
            }
            drop(pages);
            assert_eq!(RELEASES.load(SeqCst), 2);
        }
        _ => panic!("unknown test"),
    }
    assert!(!options::Options::from_environment().enabled);
    let count = MAPS.load(SeqCst);
    assert!(ExecutableMemory::allocate(&Default::default(), &[&[0]], &["late"], false).is_empty());
    assert_eq!(MAPS.load(SeqCst), count);
}
