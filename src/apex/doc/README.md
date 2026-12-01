# APEX Technical Manual

This directory contains the authoritative LaTeX source for the APEX
Technical Documentation.

## Authoritative source

- `APEX_manual_ANL.tex`
- `anl_assets/`

The source filename is intentionally revision-neutral. The formal manual
version and revision are recorded inside the document and in
`src/apex/version.py`.

## Build

A TeX distribution containing `latexmk`, `pdflatex`, TikZ, PGFPlots,
and the packages imported by the manual is required.

From `src/APEX` (or use `make -C src/APEX/docs/manual pdf` from the ACCERT root):

```bash
make -C docs/manual pdf
```

The generated file is:

```text
docs/manual/APEX_manual_ANL.pdf
```

Clean temporary files with:

```bash
make -C docs/manual clean
```

## Synchronization policy

A change to an APEX equation, assumption, default, or model behavior must
update all affected implementation paths, the LaTeX manual, relevant
regression tests, and `CHANGELOG.md` in the same pull request.

The LaTeX source is authoritative. The PDF is not kept in the repository;
build it with the command above.