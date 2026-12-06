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

From the ACCERT repository root:

```bash
make -C src/apex/doc pdf
```

The generated file is:

```text
src/apex/doc/APEX_manual_ANL.pdf
```

Clean temporary files with:

```bash
make -C src/apex/doc clean
```

## Synchronization policy

A change to an APEX equation, assumption, default, or model behavior must
update the code under `src/apex`, the LaTeX manual, the tests under
`test/apex`, and the ACCERT `CHANGELOG.md` in the same pull request.

The LaTeX source is authoritative. The PDF is not kept in the repository;
build it with the command above.