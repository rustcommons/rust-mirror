#![no_main]
use libfuzzer_sys::fuzz_target;
fuzz_target!(|data: &[u8]| {
    let _ = rust_mirror::signatures::validate_key(data);
    let _ = rust_mirror::signatures::verify(b"manifest fuzz input", data, false);
});
