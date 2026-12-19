# Publishing InvoiceFlow updates

The public [InvoiceFlow repository](https://github.com/anis-alkhatib-lab/invoiceflow) is the `origin` for the working repository. Review and publish the intended files on `main` through the usual fast-forward Git workflow.

1. Check the destination and upstream changes. Review tracked files and history, including any branch or tag you plan to publish.

   ```sh
   git remote get-url origin
   git fetch origin
   git status --short --branch
   git log --oneline --left-right origin/main...HEAD
   git ls-files
   ```

2. Selectively stage reviewed changes. Use `git add -- path/to/file` for reviewed new files. Keep local credentials, runtime data, and development resources in ignored paths. Review the staged diff and scan the intended Git history for secrets. Publish synthetic invoices and Excel files only after checking their source and metadata. Regenerate workflow JSON when changing its definitions.

   ```sh
   python n8n/scripts/build_workflows.py
   git add -p
   git diff --cached --check
   git diff --cached --stat
   git diff --cached
   git commit -m "Describe the reviewed update"
   ```

   Use `py` in place of `python` on Windows.

3. Clone the candidate commit into a fresh temporary directory. Verify the [core checks](../README.md#tests-and-reproducibility), [benchmark](BENCHMARKS.md#reproduce), and [automation acceptance tests](../n8n/docs/VERIFICATION.md#reproduce) for the affected paths. Run the deployment checks in isolated Compose projects and inspect the captured links and files on the candidate snapshot.

4. Confirm the remote tip is an ancestor of your commit and push normally. If the branch has advanced or is protected, integrate the remote changes through your normal review process before publishing.

   ```sh
   git fetch origin
   git merge-base --is-ancestor origin/main HEAD && git push origin HEAD:main
   git ls-remote --heads origin main
   gh run list --workflow checks.yml --limit 3
   ```

After the push, verify the rendered README, screenshot paths, benchmark table, workflow JSON, synthetic examples, and Actions results on the public repository. To update the social preview, use the repository settings and upload [the portfolio preview PNG](social-preview.png). [GitHub social preview settings](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/customizing-your-repositorys-social-media-preview)
