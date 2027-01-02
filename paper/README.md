# Beyond Task Success
## When Do Agent Audits Need Execution History?

[Preprint PDF](beyond-task-success.pdf) · [Main source](main.tex) · [Offline analysis](../README.md)

## Build

Compile **preprint.tex** to produce the public version with Syed Muhammad Ali Shah’s byline and degree. It uses byline.tex and shares its body with main.tex. The displayed PDF has author metadata set after compilation. To build the anonymous review draft, compile **main.tex** separately. Keep the public repository and its identifying files out of anonymous submissions.


Open main.tex in an up-to-date TeX installation that provides the acmart package and ACM-Reference-Format bibliography style. In Overleaf, upload the contents of this directory as a project, set preprint.tex as the main file, and select XeLaTeX. For a local build with TeX Live and latexmk, use the following command.

```sh
latexmk -xelatex preprint.tex
```

The supplied PDF was built with Tectonic 0.17.0, the unmodified ACM acmart 2.22 class and its companion bibliography style. Obtain this package from [CTAN](https://ctan.org/pkg/acmart) or your TeX distribution. A Tectonic bundle with an older class can produce different pagination. With the matching class and style available, the build command is `tectonic preprint.tex`. The source archive relies on the TeX installation for these standard files. It contains all three vector figures and a cached main.bbl. Rebuild the bibliography after changing references.bib.

The anonymous review PDF has ten pages. The main text ends on page eight. The external evaluation appears in Section 6 and Appendix D. The anonymous review version has line numbers. The ACM publication citation strip and DOI are suppressed for review. Replace the review settings and metadata with the organizer's instructions if the paper is accepted. Check the page count after recompiling.

## Verify edits

The companion evidence package includes the saved outputs, analysis, tests and figure generator. To compare the data rows of all twelve LaTeX tables, run the following from its extracted root, with the path to this copy of main.tex.

```sh
python -B external/audit.py
python -B check_manuscript.py --tex paper/main.tex
```

The check is sensitive to changes in headings, order, formatting and labels. It does not evaluate prose. The evidence README gives commands for replaying the two experiments and checking the additional field audits.
