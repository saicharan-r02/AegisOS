import type { Run } from '../types.ts'

/** A fixed example so the interface can be explored without a model key. */
export const SAMPLE_RUN: Run = {
  id: 'sample',
  at: 0,
  sample: true,
  context: {
    owner: 'example-org',
    repo: 'csv-tools',
    number: '42',
    username: 'your-name',
    url: 'https://github.com/example-org/csv-tools/issues/42',
    issueText: '',
  },
  response: {
    owner: 'example-org',
    repo: 'csv-tools',
    issue_number: 42,
    issue_url: 'https://github.com/example-org/csv-tools/issues/42',
    github_username: 'your-name',
    fetched_from_github: false,
    ai_error: '',
    default_branch: 'main',
    branch: 'fix-bom-header-lookup',
    commit: 'fix(reader): strip UTF-8 BOM before reading the header row',
    pr_title: 'Fix header lookup for CSV files saved with a UTF-8 BOM',
    pr_body:
      '## What\nOpen input files with `utf-8-sig` so a byte order mark is not read as part of the first column name.\n\n## Why\nExcel adds a BOM, which made `row["id"]` raise `KeyError`.\n\n## How\nOne-line change in `read_rows`.\n\n## Testing\nAdded a test with a BOM-prefixed file.\n\n## Checklist\n- [x] Tests added\n- [ ] Docs updated\n\nFixes #42',
    analysis: {
      kind: 'bug',
      difficulty: 'easy',
      summary:
        'Reading a CSV exported from Excel fails with KeyError on the first column. The other columns work, which points at the first header name rather than the parser.',
      rootCause:
        'read_rows opens the file as "utf-8". A UTF-8 byte order mark is kept as the character U+FEFF, so the first header becomes "\\ufeffid" instead of "id".',
      affected: ['csvtools/reader.py', 'tests/test_reader.py'],
      plan: ['Open the file with the utf-8-sig codec', 'Add a regression test with a BOM-prefixed file', 'Run the existing tests'],
      patch:
        'diff --git a/csvtools/reader.py b/csvtools/reader.py\n--- a/csvtools/reader.py\n+++ b/csvtools/reader.py\n@@ -8,6 +8,7 @@ import csv\n def read_rows(path: Path) -> Iterator[dict[str, str]]:\n     """Yield one dict per data row, keyed by header."""\n-    with path.open(newline="", encoding="utf-8") as handle:\n+    # utf-8-sig drops a leading byte order mark and is a no-op without one.\n+    with path.open(newline="", encoding="utf-8-sig") as handle:\n         reader = csv.DictReader(handle)\n         for row in reader:\n             yield row\n',
      tests:
        'def test_header_lookup_ignores_bom(tmp_path):\n    source = tmp_path / "bom.csv"\n    source.write_bytes(b"\\xef\\xbb\\xbfid,name\\n1,Ada\\n")\n\n    assert next(read_rows(source))["id"] == "1"',
      risks: ['Callers that relied on the BOM appearing in the first header name would change behaviour.'],
      questions: ['Should the writer also stop adding a BOM, or keep it for Excel users?'],
    },
    guide: [
      { step_number: 1, title: 'Read the rules and claim the issue', description: 'Check the issue is open and unassigned, then comment that you would like to work on it.', command: 'https://github.com/example-org/csv-tools/issues/42' },
      { step_number: 2, title: 'Fork and clone', description: 'Fork the repository, clone your fork and add the original as upstream.', command: 'git clone https://github.com/your-name/csv-tools.git\ncd csv-tools\ngit remote add upstream https://github.com/example-org/csv-tools.git' },
      { step_number: 3, title: 'Create a branch', description: 'Never work on main.', command: 'git fetch upstream\ngit checkout -b fix-bom-header-lookup upstream/main' },
      { step_number: 4, title: 'Apply the patch and test', description: 'Save the patch from the Patch tab, apply it and run the tests.', command: 'git apply --check fix.patch && git apply fix.patch\npytest' },
      { step_number: 5, title: 'Commit, push and open the pull request', description: 'Paste the title and description from the Pull request tab.', command: 'git commit -am "fix(reader): strip UTF-8 BOM before reading the header row"\ngit push -u origin fix-bom-header-lookup' },
    ],
  },
}
