"""Encode the edited film's setups to clips and join the clips with plain cuts.

Runs in Blender (``--factory-startup``) and uses Blender's own FFmpeg writer, the
same H.264 / MPEG-4 path as every other PlanFilm film. Each setup folder of PNG
frames (``<work>/setup-NN/``) becomes ``<work>/setup-NN.mp4``; a setup whose clip is
already there and newer than its frames is left alone, so re-rendering one setup
only re-encodes that one. The joined film is written to ``--out``.

The sequencer shows the frames as they are: the scenes here use the Standard view
transform, so the look baked into the rendered frames is not graded a second time.
"""

import argparse
import json
import sys
from pathlib import Path

import bpy


def _movie_scene(name, width, frames, out):
    scene = bpy.data.scenes.new(name)
    r = scene.render
    r.fps = 24
    r.resolution_x = width // 2 * 2
    r.resolution_y = round(r.resolution_x * 9 / 32) * 2
    r.resolution_percentage = 100
    r.use_file_extension = True
    if hasattr(r.image_settings, "media_type"):
        r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "PERC_LOSSLESS"
    r.ffmpeg.audio_codec = "NONE"
    r.filepath = str(Path(out).resolve())
    scene.frame_start = 1
    scene.frame_end = frames
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.sequencer_colorspace_settings.name = "sRGB"
    r.use_sequencer = True
    r.use_compositing = False
    editor = scene.sequence_editor_create()
    strips = editor.strips if hasattr(editor, "strips") else editor.sequences
    return scene, strips


def _write(scene, out):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    tmp.unlink(missing_ok=True)
    scene.render.filepath = str(tmp.resolve())
    bpy.ops.render.render(animation=True, scene=scene.name)
    # Blender may add the frame range to a movie name; take whatever it wrote.
    written = tmp if tmp.exists() else next(iter(sorted(out.parent.glob(out.stem + ".part*.mp4"))), None)
    if written is None:
        raise RuntimeError(f"Clip was not written: {out.name}")
    written.replace(out)
    bpy.data.scenes.remove(scene)


def encode(folder, clip, width):
    """PNG frames 0001.png ... of one setup to one clip."""
    images = sorted(Path(folder).glob("[0-9][0-9][0-9][0-9].png"))
    if not images:
        raise RuntimeError(f"No frames in {folder}")
    broken = [p.name for p in images if not _complete(p)]
    if broken:
        # Blender's PNG reader crashes on a truncated file; stop with its name instead.
        raise RuntimeError(f"{Path(folder).name}: incomplete frame {broken[0]}; render this setup again")
    scene, strips = _movie_scene("Encode " + Path(folder).name, width, len(images), clip)
    strip = strips.new_image("frames", str(images[0].resolve()), 1, 1)
    for image in images[1:]:
        strip.elements.append(image.name)
    _set_length(strip, len(images))
    _write(scene, clip)
    return len(images)


def _complete(path):
    try:
        with open(path, "rb") as f:
            head = f.read(8)
            f.seek(0, 2)
            if f.tell() < 64 or head != b"\x89PNG\r\n\x1a\n":
                return False
            f.seek(-12, 2)
            return f.read()[4:8] == b"IEND"
    except OSError:
        return False


def _set_length(strip, frames):
    if hasattr(strip, "frame_final_duration"):
        try:
            strip.frame_final_duration = frames
        except (AttributeError, TypeError):
            pass


def join(clips, out, width, lengths, music=None):
    scene, strips = _movie_scene("Edit", width, sum(lengths), out)
    if music:
        strips.new_sound("music", str(Path(music).resolve()), 3, 1)
        scene.render.ffmpeg.audio_codec = "AAC"
        scene.render.ffmpeg.audio_bitrate = 256
        scene.render.ffmpeg.audio_mixrate = 48000
        scene.render.ffmpeg.audio_channels = "STEREO"
    start = 1
    for n, (clip, frames) in enumerate(zip(clips, lengths)):
        channel = 1 + n % 2  # alternate channels so neighbours never overlap
        strip = strips.new_movie(f"setup {n + 1}", str(Path(clip).resolve()), channel, start)
        _set_length(strip, frames)
        start += frames
    _write(scene, out)


def main():
    # The engine reads this script's prints as UTF-8; Blender's Python would otherwise
    # write the code page (cp1252 on Windows runners) or fail on Turkish letters.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--cuts", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--music", type=Path, help="WAV laid under the joined film")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    cuts = json.loads(args.cuts.read_text(encoding="utf-8"))
    clips, lengths = [], []
    for row in cuts:
        number, frames = row["number"], row["frames"]
        folder = args.work / f"setup-{number:02}"
        clip = args.work / f"setup-{number:02}.mp4"
        done = folder / "done.json"
        if done.exists() and (not clip.exists() or done.stat().st_mtime > clip.stat().st_mtime):
            count = encode(folder, clip, args.width)
            if count != frames:
                raise RuntimeError(f"Setup {number}: {count} frames instead of {frames}")
            # Keep the middle frame for review; the clip now holds the rest.
            images = sorted(folder.glob("[0-9][0-9][0-9][0-9].png"))
            middle = images[len(images) // 2]
            middle.replace(folder / "middle.png")
            for image in images:
                image.unlink(missing_ok=True)
            print(f"PlanFilm: çekim {number} kodlandı", flush=True)
        if not clip.exists():
            raise RuntimeError(f"Setup {number} has no clip; render it first.")
        clips.append(clip)
        lengths.append(frames)
    join(clips, args.out, args.width, lengths, args.music)
    print(f"PlanFilm: {len(clips)} çekim birleştirildi", flush=True)


if __name__ == "__main__":
    main()
