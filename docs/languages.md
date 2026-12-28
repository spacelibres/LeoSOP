# Website languages

The [language registry](../web/languages.js) contains 227 language and script
options. Each has 591 UI messages. Simplified Chinese is the source in HTML
and browser modules. English is the edited reference. Other catalogues
include Google Translate machine translations of published interface text.
Traditional Chinese was generated from Simplified Chinese. Most other
translations use the English reference. These translations have not all
been reviewed by native speakers. Some technical terms and passages remain
in English, particularly when the translated formula or a numeric limit
could not be preserved reliably. A matching key count is a structural check.

## Using the site

- Open the globe in the header. Search by endonym, translated name, English
  name or language code. Use Tab to select an option, Enter to apply it
  and Escape to close the dialog. Follow browser removes the saved override.
- An explicit supported `?lang=` takes precedence over the stored choice,
  then browser languages in preference order, then English. A shared link
  does not replace the visitor's permanent choice. The picker saves a choice
  locally and reloads the current page, retaining the URL fragment.
- For example, `?lang=zh-HK` selects Traditional Chinese, `?lang=pt-BR`
  selects Portuguese and `?lang=pa-PK` selects Shahmukhi Punjabi.
  Regional variants can share a catalogue. Languages outside the registry
  use fallback. Font coverage depends on the device.
- The station lab can replay validated saved settings. A page reload clears
  unsaved edits, local IQ files and the replay cursor. Export first if needed.
- Only the chosen catalogue is fetched from this site. If it fails, the site
  tries English and then the built-in Chinese text. No translation service
  receives runtime data. IP geolocation is a separate existing feature.
- Technical identifiers, SI units, raw engine diagnostics, timestamps,
  input formats and JSON remain stable. The language preference never
  enters the Rust solver or the receiver. Machine translations cannot
  certify field accuracy.

## Maintaining translations

Use exact, trimmed Chinese source text as the key. Keep the source UI and
all JSON catalogues in [web/locales](../web/locales) in sync. Register a new
catalogue with its BCP 47 tag, endonym and English search name. Use `tr`
for fixed dynamic UI strings and `th` for escaped text in HTML templates.
Never pass uploaded text, coordinates, filenames or solver data to them.
Keep mathematical operators, numbers, product names and measurement units
intact. Update the catalogue size guard when adding messages.

Run `cargo test --locked --test locales`, build the WASM assets with
`./scripts/build-web.ps1`, and run `node scripts/test-site.mjs`.
With the site open in Playwright, run
`playwright-cli run-code --filename=scripts/check-site.js` to exercise
language persistence, browser fallback, RTL rendering, narrow viewports,
the legacy URL, failed catalogue loads and the actual WASM receiver.
