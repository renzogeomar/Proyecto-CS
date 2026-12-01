PYTHON ?= python3
export TEXMFVAR := $(CURDIR)/output/texmf-var

.PHONY: all data figures pdf verify zip
all: data figures pdf verify zip

data:
	$(PYTHON) scripts/consolidar_resultados.py
	$(PYTHON) scripts/analizar_resultados.py

figures:
	$(PYTHON) scripts/generar_figuras.py

pdf:
	latexmk -pdf -interaction=nonstopmode -halt-on-error -outdir=output main.tex
	cp output/main.pdf output/articulo_ieee.pdf

verify:
	$(PYTHON) scripts/verificar_articulo.py

zip:
	$(PYTHON) scripts/empaquetar.py
