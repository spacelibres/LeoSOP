//! Transform the pinned offline recordings, without exporting raw IQ.
fn main() -> anyhow::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    anyhow::ensure!(
        args.is_empty() || args == ["--check"],
        "use downlink_pack [--check]"
    );
    let packed = leosop::receiver::downlink::pack::build()?;
    if !args.is_empty() {
        anyhow::ensure!(
            std::fs::read("data/downlink.bin")? == packed,
            "archive differs"
        );
        println!("Both recordings reproduced byte for byte.");
        return Ok(());
    }
    std::fs::write("data/downlink.bin", &packed)?;
    println!(
        "Wrote {} bytes for 1009 Qin and 17 legacy observations.",
        packed.len()
    );
    Ok(())
}
