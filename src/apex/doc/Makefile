LATEXMK ?= latexmk
MANUAL  := APEX_manual_ANL

.PHONY: pdf clean

pdf:
	$(LATEXMK) -pdf -interaction=nonstopmode -halt-on-error $(MANUAL).tex

clean:
	$(LATEXMK) -C $(MANUAL).tex
