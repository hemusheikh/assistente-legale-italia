# Italian Legal and Public Administration Assistant for Claude

A local Claude Code plugin for Italian legal and public-administration research, source and document checks, certified-email receipts and potential deadlines. It includes six skills and two local Python tools. **This is not legal advice** and does not replace a qualified professional.

## Requirements and quickstart

You need Claude Code with local-plugin support and Python 3 for the optional tools. Access to current sources depends on the browsing tools available in your own session. Extract the ZIP, open a shell in the extracted directory and validate the structure:

```sh
claude plugin validate .
```

Load the plugin for a local session:

```sh
claude --plugin-dir "$(pwd)"
```

Ask a research question or invoke a plugin skill, for example `/assistente-legale-italia:ricerca-italia` or `/assistente-legale-italia:pratica-pa`. Claude Code availability, access and tools depend on your environment and are not included. See [Claude Code plugins](https://code.claude.com/docs/en/plugins/overview) and [skills](https://code.claude.com/docs/en/skills).

## Optional local tools

```sh
python3 skills/ricerca-italia/scripts/citazioni.py --help
python3 skills/ricerca-italia/scripts/pec.py --help
```

The first matches detected citations against a user-supplied reading register; it does not fetch sources or prove that law is current or correctly applied. The second extracts fields from XML/EML receipts; **it does not verify S/MIME signatures**, send messages or determine legal effect. Keep inputs and registers outside the plugin. Outputs are aids and require human review.

`python3 tools/inspect_plugin.py` creates three local pages in `inspection/` from the installed manifest and skills without case data. Open `inspection/overview.html` in a browser. The pages do not validate model behavior.

## More tools

[Centro Command on Gumroad](https://centrofounder.gumroad.com)
