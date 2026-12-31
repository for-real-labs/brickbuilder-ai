# Pip lab

From the [repository root](../../README.md#run-locally), run `npm start` and choose **Pip lab** in the local header, or open `/pip-lab` on the frontend URL. **Run offline sample** builds a scripted lighthouse with the Standard sandbox, checks and renderer. It needs the parts library and makes no provider calls.

For a new text build, set the model, budget and limits in **Brief & setup**. Adjust retrieval under **Find references** and add instructions under **Design** or **Review & revise**. **Save harness** stores your edits in this checkout. **Save & generate** runs Standard or the default Premium workshop with your local API keys and can incur provider charges. Lab settings only affect generations launched here. Each run uses a fresh interpreter so edits to the agent source also take effect on the next run.

Select a timeline entry to inspect the stage, its prompts, tool inputs, results and any provider-returned reasoning summaries. Images are represented by placeholders in prompt text. Source hints identify implementation files. The file list records first Python read attempts per stage for the engine, catalog, LDraw and run directories. It excludes native and sandbox subprocess I/O. **Load settings into harness** restores the selected run's inputs for another experiment.

The local server keeps prompts, traces and generated files under the ignored `backend/.pip-lab/` directory. Treat this directory as private. Lab builds stay separate from normal app history.
