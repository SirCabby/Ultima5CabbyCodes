# Ultima5CabbyCodes - Ultima V save editor (Python + Qt, nothing to compile)
PY ?= python3

# Per-machine paths, kept out of git: copy config.mk.example to config.mk and set
# them there (or pass them on the command line). They may contain spaces and are
# only ever used quoted below.
#   SAVES        the save folder (with GOG: cloud_saves; default: the folder above this one)
#   GAME         the Ultima V game folder (ULTIMA.EXE, DATA.OVL, BRIT.DAT, TILES.16, ...); found from SAVES if empty
#   INSTALL_DIR  where `make install` puts a ready-to-run copy of the editor
#   PORT         where `make serve` serves the map's web page (http://localhost:PORT/)
SAVES       ?= ..
GAME        ?=
INSTALL_DIR ?=
PORT        ?= 8080
-include config.mk

export PYTHONDONTWRITEBYTECODE = 1

.PHONY: run test check install web serve

run:            ## start the editor on $(SAVES)
	$(PY) u5editor.py "$(SAVES)"

test:           ## unit + headless GUI tests (real saves and game files are only ever read)
	U5_SAVES="$(SAVES)" U5_GAME="$(GAME)" QT_QPA_PLATFORM=offscreen $(PY) -m unittest discover -s tests

check:          ## verify the save files in $(SAVES) read and write back identically
	$(PY) -m u5save check "$(SAVES)"

web:            ## make the map web page's data (web/data) from the game's files ($(GAME), else found from $(SAVES))
	$(PY) -m u5save web web/data "$(if $(GAME),$(GAME),$(SAVES))"

serve: web      ## serve the map web page at http://localhost:$(PORT)/ (Open save... reads a save; Ctrl+C stops it)
	@echo "The map: http://localhost:$(PORT)/"
	$(PY) -m http.server $(PORT) --bind 127.0.0.1 --directory web

install:        ## copy the editor to $(INSTALL_DIR) and verify the copy
	@test -n "$(INSTALL_DIR)" || { echo "Set INSTALL_DIR in config.mk (e.g. <your save folder>/u5-save-editor)"; exit 1; }
	$(PY) tools/install.py "$(INSTALL_DIR)"
