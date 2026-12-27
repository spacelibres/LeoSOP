use leosop::carrier_phase::replay::replay_wut;
use std::path::Path;

fn main() -> anyhow::Result<()> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("data/field/controls/splitter");
    println!("{}", serde_json::to_string_pretty(&replay_wut(&dir)?)?);
    Ok(())
}
