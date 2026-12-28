//! Validate the shipped static catalogues without querying a translation service.
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

type Messages = BTreeMap<String, String>;

fn read(file: &str) -> String {
    fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("web").join(file)).unwrap()
}

fn catalogue(code: &str) -> Messages {
    serde_json::from_str(&read(&format!("locales/{code}.json"))).unwrap()
}

#[test]
fn catalogue_inventory_and_scientific_notation() {
    let registry = read("languages.js");
    let json = registry.split_once("export const languages = ").unwrap().1;
    let mut languages: BTreeMap<String, [String; 2]> =
        serde_json::from_str(json.trim().trim_end_matches(';')).unwrap();
    assert!(languages.remove("zh-CN").is_some());
    let files: BTreeSet<String> =
        fs::read_dir(Path::new(env!("CARGO_MANIFEST_DIR")).join("web/locales"))
            .unwrap()
            .map(|f| f.unwrap().file_name().into_string().unwrap())
            .collect();
    assert_eq!(
        files,
        languages.keys().map(|k| format!("{k}.json")).collect()
    );
    let reference = catalogue("en");
    let version = env!("CARGO_PKG_VERSION");
    assert!(read("i18n.js").contains(&format!("languages.js?v={version}")));
    assert!(read("i18n.js").contains(&format!("Object.keys(pack).length === {}", reference.len())));
    for (code, names) in languages {
        assert!(names.iter().all(|name| !name.trim().is_empty()));
        assert!(code.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-'));
        let messages = catalogue(&code);
        assert!(
            messages.keys().eq(reference.keys()),
            "key mismatch in {code}"
        );
        if code != "en" {
            assert_ne!(
                messages, reference,
                "{code} is a copy of the English catalogue"
            );
        }
        for (key, text) in &messages {
            assert!(
                !text.trim().is_empty() && !text.contains(['<', '>', '\u{202e}', '\u{202d}']),
                "{code}: {key}"
            );
            for token in [
                "≤",
                "≥",
                "eᵀS⁻¹e ≤ 5.991",
                "1009",
                "8192",
                "LeoSOP",
                "bₖ",
                "d₀",
            ] {
                if reference[key].contains(token) {
                    assert!(text.contains(token), "{code}: {key} lost {token}");
                }
            }
            if key.contains('≤') {
                assert!(!text.contains('≥'), "{code}: reversed comparison");
            }
        }
        let d = messages;
        assert!(d["三维误差 ≤ 1 cm"].contains("≤ 1 cm"));
        assert!(d["仰角 ≥ 10°"].contains("≥ 10°"));
        assert!(d["≤ 1 cm / 尝试"].contains("≤ 1 cm"));
    }
}

#[test]
fn chinese_source_strings_have_catalogue_entries() {
    let reference = catalogue("en");
    let check = |s: &str| {
        let key = s.trim();
        if key.chars().any(|c| ('\u{3400}'..='\u{9fff}').contains(&c)) {
            assert!(reference.contains_key(key), "missing translation for {key}");
        }
    };
    let version = env!("CARGO_PKG_VERSION");
    for file in ["index.html", "selftest.html", "downlink.html"] {
        let html = read(file);
        assert!(html.contains(&format!("i18n.css?v={version}")));
        for part in html.split("<script") {
            let part = part
                .split_once("</script>")
                .map_or(part, |(_, after)| after);
            for tag in part.split('<') {
                if let Some((attrs, body)) = tag.split_once('>') {
                    check(body);
                    for value in attrs.split('"').skip(1).step_by(2) {
                        check(value);
                    }
                }
            }
        }
    }
    for file in [
        "app.js",
        "downlink.js",
        "product.js",
        "orbits.js",
        "orbit-data.js",
        "site.js",
        "theme.js",
        "selftest.html",
        "i18n.js",
    ] {
        let script = read(file);
        if !matches!(file, "theme.js" | "i18n.js") {
            assert!(script.contains(&format!("i18n.js?v={version}")));
        }
        for line in script.lines() {
            for value in line.split('"').skip(1).step_by(2) {
                check(value);
            }
        }
    }
}
