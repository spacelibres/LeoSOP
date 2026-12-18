//! Emit a synthetic JSON input to exercise the truth-free fit-batch command.
use leosop::pnt::{
    generate_observations, generate_scene, ClockProcess, CorrectedBatch, SingleReceiverOptions,
};

fn main() -> leosop::Result<()> {
    let opts = SingleReceiverOptions {
        n_epochs: 320,
        ..Default::default()
    };
    let scene = generate_scene(&opts)?;
    let data = generate_observations(&scene, &opts)?;
    let input = CorrectedBatch {
        epoch_times_s: scene.epoch_times_s,
        satellites: scene.satellites,
        wavelength_m: scene.wavelength_m,
        observations: data.observations,
        sigma: [
            opts.sigma_pseudorange_m,
            opts.sigma_carrier_m,
            opts.sigma_doppler_m_s,
            opts.sigma_doppler_rate_m_s2,
        ],
        clock: ClockProcess::default(),
        robust: true,
    };
    serde_json::to_writer(std::io::BufWriter::new(std::io::stdout().lock()), &input)?;
    Ok(())
}
