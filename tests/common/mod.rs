use std::path::PathBuf;

pub fn recording(relative: &str) -> PathBuf {
    let root = std::env::var_os("LEOSOP_IQ_ROOT")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"D:\StarlinkBeacon\data\raw"));
    let file = root.join(relative);
    assert!(file.is_file(),"Missing {}. Set LEOSOP_IQ_ROOT to the directory containing legacy_wideband and ut_250msps.",file.display());
    file
}
