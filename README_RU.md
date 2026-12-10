# PaintCraft Studio PRO 2

Windows desktop app inspired by the documented workflow of ColoringByNumberCreator. This is an independent implementation, not a copy of that repository's source.

## Features
- Load common image formats and downscale huge photos safely for processing
- Auto palette calculation with K-means
- Editable palette color swatches; apply the edited palette by regenerating
- Posterized color result and numbered contour sheet
- Small-region merging, high/simplified detail mode
- Adjustable line color and pixel-art upscale factors 1x–12x
- Export numbered PNG, colored PNG, 300-DPI PDF, color legend PNG, palette CSV
- Optional tiled output in equal-size grid pages
- Settings saved locally
- Processing runs in QThread, with UI responsive during generation

## Build on GitHub
Copy all project files into your GitHub repository, commit and push. Actions → Build PaintCraft Studio PRO 2 for Windows. Download artifact `PaintCraftStudioPRO2-Windows` from successful run. Artifact contains the app folder; run `PaintCraftStudioPRO2.exe`. Inno Setup script is included if you want to package it as an installer.

## Requirements for local development
Python 3.12 recommended:
`pip install -r requirements.txt`
`python src/main.py`

Note: generated outputs are raster PNG/PDF. Review tiled page layout and print scaling in your printer/PDF viewer before production printing.
