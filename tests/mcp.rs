#![cfg(feature = "mcp")]

use leosop::pnt::experiment;
use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{channel, Receiver};
use std::time::Duration;

struct Client {
    server: Child,
    responses: Receiver<String>,
}

impl Drop for Client {
    fn drop(&mut self) {
        let _ = self.server.kill();
        let _ = self.server.wait();
    }
}

impl Client {
    fn connect() -> Self {
        let mut server = Command::new(env!("CARGO_BIN_EXE_leosop-mcp"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .unwrap();
        let output = server.stdout.take().unwrap();
        let (sender, responses) = channel();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if sender.send(line).is_err() {
                    break;
                }
            }
        });
        Self { server, responses }
    }

    fn send(&mut self, value: Value) {
        writeln!(self.server.stdin.as_mut().unwrap(), "{value}").unwrap();
    }

    fn rpc(&mut self, id: u32, method: &str, params: Value) -> Value {
        self.send(json!({"jsonrpc":"2.0","id":id,"method":method,"params":params}));
        let line = self
            .responses
            .recv_timeout(Duration::from_secs(30))
            .expect("MCP response timeout or EOF");
        let reply: Value = serde_json::from_str(&line).expect("stdout must be JSON-RPC only");
        assert_eq!(reply["jsonrpc"], "2.0");
        assert_eq!(reply["id"], id, "{reply}");
        reply
    }

    fn call(&mut self, id: u32, name: &str, args: Value) -> Value {
        let response = self.rpc(id, "tools/call", json!({"name":name,"arguments":args}));
        assert!(
            response.get("error").is_none() && response["result"]["isError"] != true,
            "{response}"
        );
        response["result"]["structuredContent"].clone()
    }
}

#[test]
fn stdio_contract_and_shared_solver() {
    let mut c = Client::connect();
    let hello=c.rpc(1,"initialize",json!({
        "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"integration","version":"1"}
    }));
    assert_eq!(
        hello["result"]["serverInfo"]["version"],
        env!("CARGO_PKG_VERSION"),
        "{hello}"
    );
    assert!(hello["result"]["capabilities"]["tools"].is_object());
    c.send(json!({"jsonrpc":"2.0","method":"notifications/initialized"}));
    let list = c.rpc(2, "tools/list", json!({}));
    let tools = list["result"]["tools"].as_array().unwrap();
    assert_eq!(tools.len(), 8, "{list}");
    for tool in tools {
        assert_eq!(tool["annotations"]["readOnlyHint"], true);
        assert_eq!(tool["inputSchema"]["additionalProperties"], false, "{tool}");
    }
    let args = json!({"lat":-33.87,"lon":151.21,"alt":45,"n_sats":8,"n_epochs":40,
        "trials":3,"seed":42,"scenario":"combined","wls":false,"wnbls":true});
    let config = serde_json::from_value(args.clone()).unwrap();
    let single = c.call(3, "leosop_experiment", args.clone());
    let paired = c.call(4, "leosop_compare", args.clone());
    assert_eq!(single, paired["reports"][0]);
    let native = experiment::compare(config).unwrap();
    for (i, report) in native.iter().enumerate() {
        let r = &paired["reports"][i];
        assert_eq!(r["source"], "synthetic");
        assert_eq!(r["solved"], report.solved);
        assert_eq!(r["failed"], report.failures.len());
        assert_eq!(r["config"], serde_json::to_value(report.config).unwrap());
        if let Some(stats) = &report.statistics {
            assert!(
                (r["statistics"]["rmse_3d_m"].as_f64().unwrap() - stats.rmse_3d_m).abs() < 1e-12
            );
            assert_eq!(r["statistics"]["within_1cm_3d"], stats.within_1cm_3d);
        } else {
            assert!(r["statistics"].is_null());
        }
    }
    let orbit = c.call(
        5,
        "leosop_visibility",
        json!({"lat":59.92,"lon":10.79,"alt":50,"elapsed_s":0}),
    );
    assert_eq!(orbit["catalog_size"], 10540);
    assert_eq!(orbit["count"], 90);
    assert_eq!(
        orbit["highest"][0]["satellite"].as_str().unwrap().trim(),
        "STARLINK-3046"
    );
    for (key, value) in [
        ("lat", json!(91)),
        ("trials", json!(101)),
        ("seed", json!(u32::MAX)),
        ("path", json!("anything")),
        ("n_epochs", json!(-1)),
    ] {
        let mut invalid = args.clone();
        invalid[key] = value;
        let rejected = c.rpc(
            6,
            "tools/call",
            json!({"name":"leosop_experiment","arguments":invalid}),
        );
        assert!(
            rejected["error"].is_object() || rejected["result"]["isError"] == true,
            "{rejected}"
        );
    }
    let args = json!({"float_cycles":[0.5], "variance_cycles2":[0.0002], "ratio_threshold":3.0});
    let tied = c.call(20, "leosop_phase_check", args.clone());
    assert_eq!(tied["audit"]["ratio_passed"], false);
    assert_eq!(tied["audit"]["candidates"]["ratio"], 1.0);
    assert_eq!(tied["audit"]["anchor_status"], "missing");
    let mut anchored = args.clone();
    anchored["float_cycles"] = json!([1.0]);
    let unverified = c.call(21, "leosop_phase_check", anchored.clone());
    assert_eq!(unverified["audit"]["ratio_passed"], true);
    assert!(unverified["audit"]["anchored_candidate"].is_null());
    anchored["anchors"] = json!([{"center_cycles":0., "max_error_cycles":0.01}]);
    let conflict = c.call(22, "leosop_phase_check", anchored.clone());
    assert_eq!(conflict["audit"]["anchor_status"], "conflict");
    assert_eq!(conflict["audit"]["conflicting_channels"], json!([0]));
    assert!(conflict["audit"]["anchored_candidate"].is_null());
    anchored["anchors"][0]["center_cycles"] = json!(1.);
    let accepted = c.call(23, "leosop_phase_check", anchored);
    assert_eq!(accepted["audit"]["anchored_candidate"], json!([1]));
    assert!(accepted["audit"]["candidates"]["ratio"].is_null());
    for (key, value) in [
        ("ratio_threshold", json!(1.)),
        ("variance_cycles2", json!([-1.])),
        ("float_cycles", json!(vec![0.; 65])),
        ("anchors", json!([])),
        (
            "anchors",
            json!([{"center_cycles":0., "max_error_cycles":0.5}]),
        ),
        ("covariance", json!([[1.]])),
    ] {
        let mut invalid = args.clone();
        invalid[key] = value;
        let result = c.rpc(
            24,
            "tools/call",
            json!({"name":"leosop_phase_check","arguments":invalid}),
        );
        assert!(
            result["error"].is_object() || result["result"]["isError"] == true,
            "{result}"
        );
    }
    let mut reset: Value =
        serde_json::from_str(include_str!("../docs/origin-example.json")).unwrap();
    let out = c.call(25, "leosop_phase_check", reset.clone());
    assert_eq!(out["model"], "shared_reference");
    assert_eq!(out["audit"]["local_reset"]["local_reset_consistent"], true);
    assert_eq!(out["audit"]["anchored_candidate"], json!([2]));
    assert_eq!(out["audit"]["absolute_integer_origin_verified"], false);
    reset["origin"]["record"]["logs"][1]["samples"][1]["witness_turns"] = json!(0);
    let veto = c.call(26, "leosop_phase_check", reset);
    assert_eq!(
        veto["audit"]["local_reset"]["local_reset_consistent"],
        false
    );
    assert!(veto["audit"]["anchored_candidate"].is_null());
    let mut epoch: Value =
        serde_json::from_str(include_str!("../docs/clock-example.json")).unwrap();
    let clocks = c.call(27, "leosop_orbit_clock", epoch.clone());
    assert!((clocks["fit"]["radial_m"].as_f64().unwrap() - 0.1).abs() < 1e-12);
    assert_eq!(clocks["fit"]["beams"].as_array().unwrap().len(), 2);
    epoch["radial"]["satellite"] = json!("unrelated");
    let rejected = c.rpc(
        28,
        "tools/call",
        json!({"name":"leosop_orbit_clock","arguments":epoch}),
    );
    assert_eq!(rejected["result"]["isError"], true);
    let replay = c.call(
        32,
        "leosop_downlink",
        json!({"mode":"qin","elapsed_ms":7606,"baseline_m":3010.,"skew_ns":0.,"turns":1}),
    );
    assert_eq!(replay["accepted"], 1009);
    assert_eq!(
        replay["channels"][5]["last"]["pair"]["reset_ok"],
        json!([true, false])
    );
    assert!(replay["receiver_fix"].is_null());
    let evidence = c.call(7, "leosop_evidence", json!({}));
    assert_eq!(evidence["docs/qin-timing.json"]["timing"]["frames"], 1009);
    assert_eq!(
        evidence["docs/starloc-complete78.json"]["simultaneous_sites"],
        1
    );
    assert_eq!(c.rpc(8, "ping", json!({}))["result"], json!({}));
    let catalog = c.call(9, "leosop_algorithms", json!({}));
    assert_eq!(catalog["live_verification"], false);
    assert_eq!(catalog["version"], env!("CARGO_PKG_VERSION"));
    assert!(catalog["families"].as_array().unwrap().len() >= 17);
    let detail = c.call(10, "leosop_algorithms", json!({"family":"clock"}));
    assert_eq!(detail["families"].as_array().unwrap().len(), 1);
    assert!(detail["proofs"]["radial_clock_separation"]
        .as_str()
        .unwrap()
        .contains("a ≠ b"));
    assert_eq!(detail["references"]["dual"]["kind"], "paper");
    assert_eq!(detail["references"]["rtklib"]["kind"], "project");
    for args in [json!({"family":"missing"}), json!({"path":"file.lean"})] {
        let result = c.rpc(
            11,
            "tools/call",
            json!({"name":"leosop_algorithms","arguments":args}),
        );
        assert!(result["error"].is_object() || result["result"]["isError"] == true);
    }
}
