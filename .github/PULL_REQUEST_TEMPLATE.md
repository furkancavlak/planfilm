## What changed and why

<!-- One or two sentences. Turkish is fine too. / Bir iki cümle. Türkçe de olur. -->

Linked issue: # <!-- One issue per pull request. A typo or another small fix needs none. / Her pull request tek konu. Yazım hatası gibi küçük işlerde gerekmez. -->

## Checklist

Tick only what you actually did. / Yalnızca gerçekten yaptığını işaretle.

- [ ] `python -m unittest discover -s tests -v` passes (run it with the Python in `.venv`)
- [ ] `python -m planfilm inspect examples/avlu.json` passes
- [ ] If a Blender script (`planfilm/blend_*.py`) changed: I rendered one example frame and looked at it
- [ ] If the picture changed: the same frame before and after is attached below
- [ ] The change holds no personal drawings, model outputs, absolute device paths or keys
- [ ] If a shared data format changed: `docs/contract.txt`, the producer, the consumer and the tests are updated together
- [ ] **Required:** I read and accept the [contribution terms](https://github.com/furkancavlak/planfilm/blob/main/CONTRIBUTING.md#contribution-terms) / [Katkı şartlarını](https://github.com/furkancavlak/planfilm/blob/main/CONTRIBUTING.tr.md#katkı-şartları) okudum, kabul ediyorum

AI assistance is welcome; if you used it, say which tool and for what.
