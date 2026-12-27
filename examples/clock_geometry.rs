use leosop::clock::geometry::clock_geometry;
use std::path::Path;
fn main() -> anyhow::Result<()> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("data/field/controls/cors-clock");
    println!("{}", serde_json::to_string_pretty(&clock_geometry(&dir)?)?);
    Ok(())
}
