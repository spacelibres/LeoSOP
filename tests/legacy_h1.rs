use leosop::receiver::frontend::decode_h1_with_ratio;
use leosop::receiver::legacy::read_npy_complex64;
use leosop::receiver::pss::{acquire_pss_480, estimate_pss_cfo_480};
use std::path::Path;

#[test]
#[ignore]
fn legacy_wideband_first_frame() {
    let path = Path::new(r"D:\StarlinkBeacon\data\raw\legacy_wideband\Starlink_Downlink_IQ.npy");
    if !path.exists() {
        return;
    }
    let iq = read_npy_complex64(path, 2_000_000).unwrap();
    println!("samples {}", iq.len());
    let coarse = acquire_pss_480(&iq, 630_000.0, 650_000.0, 1.0, 0.0).unwrap();
    let cfo = estimate_pss_cfo_480(&iq, coarse.0).unwrap();
    let fine = acquire_pss_480(&iq, coarse.0 - 100.0, coarse.0 + 100.0, 0.5, cfo).unwrap();
    println!("coarse {:?} cfo {} fine {:?}", coarse, cfo, fine);
    for epoch in [coarse.0, fine.0, 639_992.0, 640_056.0] {
        for freq in [cfo, 0.0] {
            match decode_h1_with_ratio(&iq, epoch, 1.0, freq, 1.0) {
                Ok(h1) => println!(
                    "epoch {} freq {} -> {:08X} {:08X} crc={} q={}",
                    epoch, freq, h1.words[0], h1.words[1], h1.header.crc_ok, h1.header.quantity
                ),
                Err(error) => println!("epoch {} freq {} error {}", epoch, freq, error),
            }
        }
    }
}
