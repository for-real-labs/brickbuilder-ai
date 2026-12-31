# Pip Premium generic motion trials

These local trials used fresh text, automatic retrieval, the public reference library, no private approvals, up to two revisions and a $2 cap per run. The designer could choose another mechanism or a fixed build. A donor supplies the bearing interface, not the entire object or its moving load.

| Exact prompt | First run | Fresh retry |
|---|---|---|
| A coastal radar station | $1.706 · 794 parts · antenna rotated 360° | — |
| A windmill | $1.827 · 1,975 parts · sails and fantail each rotated 360° | — |
| A little yellow inspection robot with a single camera eye | $1.291 · 300 parts · fixed head | $1.106 · 338 parts · 103-piece camera head panned 90° |
| A dump truck | $1.723 · 600 parts · fixed bed | $1.695 · 499 parts · 126-piece bed tilted from 15° to 35° |
| A laptop computer | $1.791 · 739 parts · screen tilted but could not close | $1.061 · invalid nested panel rotation in all drafts |

Seven exports passed saved assembly replay, part inventory, the frontend LDraw reader and guide navigation checks. Only two of five initial generations demonstrated the main function. Four subjects demonstrated it across eight generations. The code changed between retries, and fresh drafts are stochastic. This is exploratory evidence. No physical load testing was performed.

## Findings

- The radar and windmill used 3680 and 3679 from the Mustang grille. The robot used the same joint once rigid details could travel on the moving head. The larger rotor and the fantail were tested individually. Verify the most specific section label to avoid crediting both rotors for one test.
- Both truck joints used 3937 and 3938 from the Classic Turbo windscreen. The initial verifier found a blocked lower stop at 12° and insufficient travel at 30°. A neighboring stop at 15° yielded 34.6 LDU vertical change on the unchanged export. The hoist moved independently and failed the lift threshold. A level bed and linked hoist remain unproven.
- A sideways turntable with extra support height folded over a test deck. The fresh laptop placed another side panel inside that tilted frame. The new diagnostic and the fixes for unsupported trim and disconnected tilted loads were verified on fixtures after generation. Their effect on fresh generation has not been measured.
- The owner report distinguishes suggested donor options, installed bearing hardware and checks of the moving load. Matching part IDs alone do not establish donor use. These local runs wrote local files only.

To reproduce the engine checks with LDraw installed, run the workshop bearing plan, functional and motion fit test files under backend/tests with pytest. Retain both the original report and the separate measurement when rechecking a previously exported model.
