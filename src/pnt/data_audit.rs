//! Capture readiness audit for absolute PNT.
//!
//! Inventory metadata only. Unknown or unverified requirements fail closed.
//! Raw IQ denotes a known external file, not a vendored recording.

use serde::Serialize;

#[derive(Debug, Clone, Serialize)]
pub struct CaptureAudit {
    pub name: String,
    pub frames: usize,
    pub satellites: usize,
    /// Maximum independently identified tracks inside one receiver epoch.
    pub simultaneous_satellites: usize,
    pub same_timebase: bool,
    pub timing_metadata: bool,
    pub receiver_truth: bool,
    pub raw_iq: bool,
    pub precise_orbit_clock: bool,
    pub calibrated_ranges: bool,
    pub notes: String,
}

impl CaptureAudit {
    pub fn absolute_pnt_ready(&self) -> bool {
        self.satellites >= self.simultaneous_satellites
            && self.simultaneous_satellites >= 4
            && self.same_timebase
            && self.timing_metadata
            && self.receiver_truth
            && self.raw_iq
            && self.precise_orbit_clock
            && self.calibrated_ranges
    }
}

/// Static inventory of reported captures. No filesystem or live IQ probe.
pub fn audit_captures() -> Vec<CaptureAudit> {
    vec![
        CaptureAudit {
            name: "legacy_wideband 480 MS/s".into(),
            frames: 17,
            satellites: 1,
            simultaneous_satellites: 1,
            timing_metadata: false,
            same_timebase: true,
            receiver_truth: false,
            raw_iq: true,
            precise_orbit_clock: false,
            calibrated_ranges: false,
            notes: "Satellite 2472 tracked; 24 ms capture; no receiver position and no simultaneous second satellite.".into(),
        },
        CaptureAudit {
            name: "UT 250 MS/s".into(),
            frames: 10,
            satellites: 1,
            simultaneous_satellites: 1,
            timing_metadata: false,
            same_timebase: true,
            receiver_truth: false,
            raw_iq: true,
            precise_orbit_clock: false,
            calibrated_ranges: false,
            notes: "Candidate frames are sparse (about 3.2 M 480 MS/s samples apart); decoded satellite 31848; no receiver truth.".into(),
        },
        CaptureAudit {
            name: "2025-02-23 Ku (workbook)".into(),
            frames: 31,
            satellites: 2,
            simultaneous_satellites: 1,
            timing_metadata: false,
            same_timebase: false,
            receiver_truth: false,
            raw_iq: false,
            precise_orbit_clock: false,
            calibrated_ranges: false,
            notes: "Two independent captures: 5890 at 11.5 GHz and 32108 at 11.9 GHz; no receiver position; raw .bin not in the repository.".into(),
        },
        CaptureAudit {
            name: "StarLoc obs_0 (3 receivers)".into(),
            frames: 17,
            satellites: 1,
            simultaneous_satellites: 1,
            timing_metadata: false,
            same_timebase: true,
            receiver_truth: false,
            raw_iq: false,
            precise_orbit_clock: false,
            calibrated_ranges: false,
            notes: "Three synchronized 2 MHz receiver windows; designed to localize the transmitter, not the receiver; selected IQ snapshots only.".into(),
        },
    ]
}

pub fn readiness_summary() -> String {
    let captures = audit_captures();
    let ready = captures
        .iter()
        .filter(|capture| capture.absolute_pnt_ready())
        .count();
    format!(
        "{} captures audited, {} absolute-PNT-ready",
        captures.len(),
        ready
    )
}
