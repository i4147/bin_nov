#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement mosaic.py, a Termux script that builds a photo mosaic from a folder of tile images with an alpha-blend overlay of the target.

## Goal
Load tile images, resize them, and for each cell of a grid over the target image pick the tile whose average color is closest, composing a tile layer that is blended with the target image before saving. Input/output paths, grid size, tile size, and blend strength are module constants edited before running.

## Interface
- load_tiles(tiles_folder: Path, tile_size: tuple[int, int] = (50, 50)) -> tuple of (tiles array, tile average colors array): scans os.listdir for files ending (lowercased) with .jpg, .jpeg, .png, .bmp, or .webp; reads each with cv2.imread in color mode (None results skipped), resizes to tile_size, and records the per-image channel means over axes (0, 1); no valid images raises ValueError naming the folder; prints progress and the loaded count; numpy is imported inside the function.
- create_mosaic_blended(target_image_path: Path, tiles: Any, tile_avg_colors: Any, grid_size: tuple[int, int] = (100, 100), alpha: float = 0.3): reads the target (None raises FileNotFoundError naming the path); grid_size is (columns, rows); resizes the target to columns times tile width by rows times tile height; for each cell computes its average color, picks the nearest tile by Euclidean distance over tile average colors, and pastes it into a uint8 tile layer; returns cv2.addWeighted(tile_layer, 1.0 - alpha, target_resized, alpha, 0).

## Behavior & Invariants
- The main guard defines the constants to configure: FOLDER_OF_IMAGES, IMAGE_TO_MAKE, OUTPUT_IMAGE ("mosaic_blended_result.png"), GRID_ROWS_COLS (120, 120), INDIVIDUAL_TILE_SIZE (40, 40), OVERLAY_STRENGTH (0.35); it runs load_tiles then create_mosaic_blended with those values, writes the result with cv2.imwrite, prints a success line with the output name, and prints "Error: <reason>" on any exception.
- cv2 is imported at module level; numpy only inside the functions.

## Constraints
Termux shebang; from __future__ import annotations; third-party exactly: cv2 and numpy (as used above); stdlib os, pathlib, typing.
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2


def load_tiles(tiles_folder: Path, tile_size: tuple[int, int] = (50, 50)):

    import numpy as np

    tiles = []
    tile_avg_colors = []
    valid_extensions = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
    print("Loading and processing tile images...")
    for filename in os.listdir(tiles_folder):
        if filename.lower().endswith(valid_extensions):
            img_path = Path(tiles_folder).joinpath(filename)
            img = cv2.imread(img_path, cv2.IMREAD_COLOR)
            if img is not None:
                img_resized = cv2.resize(img, tile_size)
                tiles.append(img_resized)
                avg_color = img_resized.mean(axis=(0, 1))
                tile_avg_colors.append(avg_color)
    if not tiles:
        msg = f"No valid images found in folder: {tiles_folder}"
        raise ValueError(msg)
    print(f"Successfully loaded {len(tiles)} tile images.")
    return np.array(tiles), np.array(tile_avg_colors)


def create_mosaic_blended(
    target_image_path: Path,
    tiles: Any,
    tile_avg_colors: Any,
    grid_size: tuple[int, int] = (100, 100),
    alpha: float = 0.3,
):

    import numpy as np

    target_img = cv2.imread(target_image_path, cv2.IMREAD_COLOR)
    if target_img is None:
        msg = f"Could not open target image: {target_image_path}"
        raise FileNotFoundError(msg)
    num_cols, num_rows = grid_size
    tile_h, tile_w, _ = tiles[0].shape
    new_w = num_cols * tile_w
    new_h = num_rows * tile_h
    target_resized = cv2.resize(target_img, (new_w, new_h))
    tile_layer = np.zeros((new_h, new_w, 3), dtype=np.uint8)
    print("Generating tile layout...")
    for i in range(num_rows):
        for j in range(num_cols):
            y1, y2 = i * tile_h, (i + 1) * tile_h
            x1, x2 = j * tile_w, (j + 1) * tile_w
            cell = target_resized[y1:y2, x1:x2]
            cell_avg = cell.mean(axis=(0, 1))
            distances = np.linalg.norm(tile_avg_colors - cell_avg, axis=1)
            best_match_idx = np.argmin(distances)
            tile_layer[y1:y2, x1:x2] = tiles[best_match_idx]
    print(f"Applying alpha blend overlay (Strength: {alpha})...")
    blended_mosaic = cv2.addWeighted(tile_layer, 1.0 - alpha, target_resized, alpha, 0)
    return blended_mosaic


if __name__ == "__main__":
    FOLDER_OF_IMAGES = "path/to/your/tile/folder"
    IMAGE_TO_MAKE = "path/to/your/target_image.jpg"
    OUTPUT_IMAGE = "mosaic_blended_result.png"
    GRID_ROWS_COLS = (120, 120)
    INDIVIDUAL_TILE_SIZE = (40, 40)
    OVERLAY_STRENGTH = 0.35
    try:
        tiles, tile_avgs = load_tiles(Path(FOLDER_OF_IMAGES), tile_size=INDIVIDUAL_TILE_SIZE)
        result = create_mosaic_blended(
            Path(IMAGE_TO_MAKE), tiles, tile_avgs, grid_size=GRID_ROWS_COLS, alpha=OVERLAY_STRENGTH
        )
        cv2.imwrite(OUTPUT_IMAGE, result)
        print(f"Success! Sharp blended mosaic saved as '{OUTPUT_IMAGE}'")
    except Exception as e:
        print(f"Error: {e}")
