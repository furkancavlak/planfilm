[Turkish manual](kullanim.md) · [Back to the PlanFilm README](../README.md) · [Turkish README](../README.tr.md)

# PlanFilm user manual

PlanFilm lets you tidy up a floor plan in your browser and turn it into pictures or a film with
Blender. By default, the work stays on your computer. If you turn on optional model assistance
and give permission, PlanFilm shares the drawing with your chosen provider. For your first try,
use the included plan at `examples/avlu.json`. Both pictures in this guide come from that plan
with the optional texture pack.

![Living room in the Avlu example home](example-interior.png)

## Getting started

You need Python 3.11 or newer, and Blender 4.5 LTS to render pictures and films. On Windows,
run `start.cmd` to set up a separate Python environment inside the project folder and open
Studio; on macOS and Linux run `./start.sh`. If Blender is missing, `python install.py --blender`
downloads it into the project folder (about 400 MB). If you have it somewhere PlanFilm does not
look, set the `PLANFILM_BLENDER` environment variable to the full path to the Blender
executable, or put that path on a single line in `local/blender-path.txt`.

If you are using your own virtual environment, run these commands from the main project folder.

```sh
python -m pip install -r requirements.txt
python -m planfilm doctor
python -m planfilm studio --open
```

Studio opens at `http://127.0.0.1:8848/`. You can give each project a separate workspace.
For example, run `python -m planfilm studio --workspace local/ev2 --port 8849 --open`.
Before changing the plan, export any version and files you want to keep.

On first launch, Studio opens in Turkish if your browser uses Turkish, and in English
otherwise. The TR / EN switch at the top changes the language and remembers your choice
in this browser.

## Textures and light

Open the **Setup** card below the main workspace. It shows the Blender version and path
when Blender is installed, and whether the optional material pack is ready. The download
buttons show the download sizes, and the Blender row shows how much free space it needs.
Studio starts a download only when you click its button and shows progress in the card.
Click the same button to retry an interrupted download. Studio can use the newly installed
Blender without a restart.

PlanFilm comes with built-in materials. For the wood, stone, plaster, fabric, rugs and daylight
in the sample images, download the optional [Poly Haven](https://polyhaven.com/) CC0 pack once.
It takes about 71 MB in `local/materials`. The tool checks each file's SHA-256 checksum.
Set `PLANFILM_MATERIALS` to use your own materials folder.

```sh
python tools/fetch_materials.py --list
python tools/fetch_materials.py --install
python tools/fetch_materials.py --check
```

**Cinematic** quality gives interiors sunlight from the side, reflections in the
glass and focus that changes as the camera moves. The
[Autumn Forest 04](https://polyhaven.com/a/autumn_forest_04) panorama provides a sample setting
for lighting and reflections. If you have an older pack, run
`python tools/fetch_materials.py --install cinema` to add just the 4K panorama. Without it,
PlanFilm uses the available daylight image or its built-in sky. Rendering works offline.

## The edited film

Studio starts with **Edited film** selected. PlanFilm works out the shots,
sunlight, room exposure, colour, music, and opening and closing titles from the plan. The
same film treatment applies across facades, settings, furniture and times of day, including
one- and two-storey homes and plans with angled walls.

A film in daylight or golden light ends in the evening: in the last view the sun goes down,
the rooms light up one after another and the garden lamps come on. Films set in the morning, at
dusk or at night keep one light throughout, and so does a film with a custom shot list.

The built-in titles inside the film stay in Turkish when you switch Studio to English.
To set the closing title when the film ends on an exterior shot, change the top-level
`name` in the plan JSON. In a custom shot list, `edit.setups[].title` sets the shot label
in the timeline.

Studio offers seven ready-made looks. **Stone House** brings together stone walls, a tiled
roof, a garden and Mediterranean furniture. **Luxury villa** has wide eaves, a stone and
timber facade, large windows and a garden with a pool. **Stone villa** adds an arcade of
stone arches, **Japanese-inspired villa** a low slate roof with deep eaves and timber
slats, **Modern farmhouse** white boards under a steep metal roof with a veranda,
**Concrete villa** a wide concrete frame, and **Classic mansion** cut stone, columns and a
cornice. The parts are placed on your own plan: an arcade or a veranda that finds no free
wall is left out. These looks also lower the windows of living rooms and bedrooms to the
floor in the film; the plan you saved keeps its windows. Older plans keep their saved
facade, furniture and garden choices, which Studio lists when you open the plan. You can
switch them to any of these looks. To make the older, simple film without the added
titles, lighting treatment and music, add `--film sade` to the `tour --edit` command.

**A photo of a house you like** can be the look too. At the top of the film choices, pick a
photo (JPEG or PNG) of the house. Claude Code or Codex reads its architecture: the shape,
slope and covering of the roof, the walls, an arcade, veranda or tall columns in front, a
front gable, the number, size and glazing bars of the windows, shutters, door, chimney and
colours. Studio lists what it found and which parts PlanFilm has no match for, and places
the parts on your own plan. In the film the outside windows follow the rhythm of the photo;
doors, inside walls and bathroom windows stay in place and your saved plan does not change.
The rooms and the shape of the house come from your plan, so the result is your house in
that architecture, not a copy of the house in the photo.
You need to be signed in to Claude Code or Codex on this computer. The photo is sent only
when you choose it and only to that account, and PlanFilm does not keep it. Crop
out addresses and people first.

**Without a floor plan**, add a photo that shows the front of a house under **No floor plan?**
on the first page. The model measures the width of the front, the storeys, the parts that
stand forward, the windows and the door, and PlanFilm makes a furnished plan from them. The
front comes from the photo. The depth, the rear and the rooms are guesses, because no photo
of the front shows them; change them in the editor. The measures are estimates by the model
as well, not survey data.

In **Garden**, choose what goes in front of the house. If the full furnishing pack
is available for the chosen look, PlanFilm lays out the garden to fit the house. You can
turn off the pool, seating area, dining area, flowers, lights, pets and decorations, or
turn off the whole garden. Without a supported pack, Studio asks only about the pool.
The same controls are in the editor under **Furniture and surroundings**
→ **Garden**.

The free film pack is separate from the material pack above. It contains textures and
furniture and takes about 200 MB. Most comes from
Poly Haven (CC0). The set that furnishes the stone house and its garden comes from PlanFilm's
GitHub releases (MIT). In **Brief**, press **Download pack**, which
shows the download size, or run the installer command below. PlanFilm checks file
sizes and SHA-256 checksums and preserves existing files. Without the pack it uses built-in
textures and fewer furnishings. The second command makes a draft film from the example.

```sh
python install.py --film-pack
python -m planfilm tour examples/avlu.json --edit --quality draft --out local/film
```

The film comes in **360p draft**, **720p**, **1080p** and **4K**. Studio estimates the time
for each size from the number of room and other frames. It starts with RTX 4060 Ti timings
and uses timings from your computer once it has measured a film run.
Studio shows which estimate it used. A 4K film needs about 15 GB of temporary disk space.
PlanFilm removes the frames when it finishes. On the command line use a setting such as
`--quality 360p`. The older `draft` (540p) and `final` (1080p) settings also work.
Room shots and indoor details use up to 16 samples per pixel in either draft, 128 at
720p and 1080p, and 64 at 4K. The higher pixel density at 4K makes noise finer.
Outdoor shots keep 12 samples in drafts and 28 at larger sizes.
PlanFilm composes music to fit the length of each film using `planfilm/editing/music.py`,
without external sound files.

## Make an output in four steps

1. **Plan**. Upload a JPG or PNG and enter the full width in metres of the widest
   floor, including terraces. You can also open a PlanFilm JSON file, resume a saved project,
   or use **Try the Avlu example**.
2. **Brief**. Approve the layout, choose what goes in the garden, and pick a film
   size. Studio shows an estimate beside each size. For a still, walk or short clip, choose
   from **Shot**. For these shots, you can also type a request such as
   “Show the living room looking towards the window.”
3. **Preview**. Check the floors, route, matched settings, duration and warnings.
   If Blender is installed, PlanFilm can show one draft frame for a still, usually three for a
   moving shot, or up to five for the finished edited film. Preview quality and sample counts
   can differ from the final result. You can revise your request while keeping the current
   plan. A preview is valid for 15 minutes.
4. **Output**. Choose **Create film** or **Create image** to save the plan and start work
   on your computer. Download the MP4 or PNG from the output screen. Stills also come with
   GLB and BLEND files. Keep the Studio server running until the job finishes.

PlanFilm applies the choices shown in the preview summary. Free text cannot set a custom
duration, add speech or music, or create structures missing from the drawing. A continuous
walk needs a ground-floor route that PlanFilm can verify. Choose **Apply plan and open editor**
to save the previewed plan and draw the route yourself. **Open editor** at the top opens the
saved project in a new tab.
Older editor links lead to the same editor.

## From drawing to presentation in the detailed editor

1. Choose **Upload plan** and select a JPG or PNG. Enter the total width of
   the widest floor in metres, including terraces. Choose **Preview plan** to check each floor.
   You can also open a PlanFilm JSON file.
2. Use **Compare with drawing** to check the detected walls
   over the original image. Look closely at the entrance, stair opening, floor order and
   areas the reader was unsure about. Choose layout, facade windows and passage suggestions
   separately. **Apply plan** replaces the active project with your draft.
3. For optional layout advice, use **Suggest layout**. PlanFilm sends
   the plan and, if available, the source image to your local Ollama service. Review the
   suggested room types and names, furniture and camera settings, then accept or reject them.
   Edit walls and openings yourself.
4. Open **Render**, then choose **Top view**, **Isometric** or **Interior**.
   Click **Render** to make a still.
   Start with **Draft** to check the framing. **High** renders a
   1920-pixel-wide still. A **Cinematic** interior still is 2304 × 1440 pixels
   with up to 128 samples. The BLEND scene keeps the textures. The GLB is a portable 3D
   preview with simpler materials.
5. Pick **6 sec camera move** or, in the isometric view,
   **6 sec assembly animation**. A high-quality or cinematic
   clip is a 6-second, 1280 × 720 MP4 at 24 frames per second. The cinematic interior clip
   raises the number of samples per frame from 8 to 32. The build sequence is for presentation.

### What can PlanFilm read automatically?

- For a single-storey sales plan with textured floors, the reader checks wall thickness and
  thresholds again if the initial read leaves the plan open. It looks at entrance arrows,
  door swings and coloured landings. Enter the width between the outer walls for this kind
  of drawing. Including a porch in the width can change the scale of the rooms.
- On some coloured plans with angled facades, the outside walls and windows can stay angled.
  The floor is made of small rectangles. Angled walls do not support doors or railings.
  Check the corners, partitions and furnishings in the preview. A working tour alone cannot
  tell you whether every room was read correctly.
- The reader looks for separate floors on the same page, horizontal and vertical walls,
  door swings and window lines. Closely spaced steps help it find stairs, including two-flight,
  straight and narrow turning stairs. Regular paving lines and railings help it find side
  terraces. Clear, flat drawings with the same scale on each floor work best. Dimension lines,
  hatching and thin walls can confuse the reader.
- On CAD drawings, the reader looks for pairs of thin lines and wall segments separated by
  door openings. It tries to keep the outside corner of an L-shaped home open. Clear labels
  can help it suggest separate open kitchen, dining and living areas without adding walls.
  Compare the scale and outer boundary with the original drawing. Open terraces, door swing
  direction, glazing heights and furniture positions can differ from the original.
- PlanFilm can read room labels with a local Tesseract installation and Turkish or English
  language data. On Windows it can try Windows text recognition if Tesseract is unavailable.
  It can still read the geometry without text recognition. Areas with unreadable labels
  get numbers.
- If PlanFilm warns that a floor boundary is unclear, it skips automatic furniture on
  that floor. If the ground floor is unclear, it also skips the automatic walking route.
  Compare walls, room boundaries and entrances with the drawing in the editor. Check the
  other floors separately.
- Layout suggestions use room names, available space, doors and paths through the rooms.
  Chair marks around a table and two beds side by side can help the reader decide what belongs
  there. Exact furniture models, counts and positions can differ. If the entrance and
  passages can be verified, PlanFilm adds a ground-floor route. This step runs without Blender.
- The checkbox labelled **Add 2 facade windows**, for example,
  starts off. The number varies with the plan. Orange window suggestions mark exterior
  walls where the reader found no opening and are counted separately. Have your architect
  check dimensions and openings before using the result for construction.
- The passage checkbox, for example **Add 2 suggested passages**, also starts off.
  Its count varies with the plan.
  If there is space, PlanFilm may suggest a door in the glazing of a wide terrace or a
  passage between a bedroom and dressing room. These suggestions are orange. Adding the
  terrace door turns one glazed opening into a door with a window on each side.

After **Preview plan**, pick a floor and turn on **Compare with drawing**. Click a shaded
area or its name in the list to locate it. The area count includes each rectangle in a room.
**Route** shows the ground-floor camera path and numbered stops.
**Add suggested furniture and route**, or
**Add suggested layout** when there is no route, is independent
of the facade and passage checkboxes. Your current project stays in place until you choose
**Apply plan**.

For small, crowded images, PlanFilm first looks for the walls again at a more suitable
scale. It uses the original resolution for text. Compression can merge nearby windows or
erase small letters, so upload the original image when you can. To reread a drawing in the
current workspace, open the editor with `#review` at the end of its address. The import
dialog opens a new preview using the saved scale.

### Return to the same drawing

To reopen an edited project later using the same JPG or PNG, use **Upload plan**
→ **Remember this drawing locally**. PlanFilm saves the record in
`approved-plans/` inside the selected workspace. When you choose the same file again, PlanFilm
finds the saved project and width. Clear **Use saved project**
for a fresh scan. You can rename the file. Recompressing, cropping or converting it breaks
the match.

The record keeps the plan, layout and any route. Save render files separately. If the active
project and source stay the same, the current outputs are kept. Keep private plans, drawings,
records and output folders out of public repositories.

![Isometric view of the same home](example-iso.png)

If you keep the same plan and camera and render a new interior still, use **Before / after**
to compare the two Blender outputs. The **1×** button cycles through 2× and 4× magnification.
Drag the image to examine seams, wood grain and reflections.

For a separate close-up, make a copy of the project JSON and change that floor's `camera`
setting. Enter the eye and target positions in metres. In Avlu, for instance,
`"camera": {"eye": [4.42, 6.12, 1.05], "target": [1.92, 5.45, 0.68], "lens": 37}`
focuses on the sofa. Save the new PNG beside the main interior render, with the same base
name followed by `-detail.png`. Refresh the page to see **Detail**.

**Photo comparison** uses a second image prepared outside Studio.
Use **Choose photo**, or put the image alongside the render with the same
base name followed by `-photo.png`. The tool displays the image you provide. A picture
processed elsewhere can show different scenery, furniture or architectural details. When
facade, height or material information is missing, treat the result as a design interpretation
and check the dimensions in the architectural plans before construction.

## A continuous walk from plan to rooms

The continuous walk uses one camera. You see the ground-floor plan for the first 48 frames.
Then the floors rise, the roof closes and the camera approaches the entrance from the garden.
The camera follows the route saved in the plan as `tour.path`, completing the approach at
frame 684 (28.5 seconds). It then moves continuously between the points you chose.

### Try the example

On Windows, run `avlu.cmd` to open a separate example workspace without replacing your
usual project. It uses `http://127.0.0.1:8858/` and `local/avlu-studio`. In the guided Studio,
choose **Try the Avlu example**, then pick **From plan to walkthrough** under **Shot**. In the
detailed editor, **From plan to walkthrough** is ready to use on the example plan. If a previous
session opens, download any project or outputs you want to keep first.
**Upload plan** → **Open example project**
replaces the current work.

In the detailed editor, use **Draft** and **From plan to walkthrough**
to make a silent, 50-second MP4 from the [Avlu example plan](../examples/avlu.json).
The living room starts at 28.5 seconds, the open kitchen at 35.5 seconds and the bedroom
at about 45.3 seconds. **Pick from the plan** jumps to a room.
**Timeline** downloads the chapter names and frame ranges. Render
time depends on your hardware.

### Use your own drawing

1. Choose **Upload plan**, pick a JPG or PNG and enter the real width.
   Check the detected walls and room floors. Each floor needs at least one room.
   Add missing windows with **Door / window (K)**.
2. Use **Draw route** and select an exterior door on the ground floor.
   The entrance can be on any of the four sides. The green arrow shows where the camera
   will go. If there is no door, click the exterior wall to place a 95 cm door in the proposal.
3. Click your waypoints in walking order. **Add door** adds a passage in
   an interior wall. Leave extra waypoints around corners. **Undo** reverses
   your last action.
4. Choose **Check route** to see the duration and arrival times.
   Fix any waypoint flagged for touching walls or furniture. Choose **Save route** to approve
   it, then **From plan to walkthrough** to start the shot. Import can suggest openings and a
   route. Review them or draw your own.

The route editor accepts 1 to 99 stops on the ground floor. A continuous walk between floors
needs the [advanced route format](contract.txt). On a multi-storey plan,
**Exploration tour** can move between rooms with cuts. The camera check
covers some obstacles. Watch a draft to check furniture edges and door leaves before
rendering at high quality.

To run the example walk from the command line, use this command.

```sh
python -m planfilm tour examples/avlu.json --walk --quality draft --out local/out
```

## Furniture and surroundings

Open **Furniture and surroundings** in the editor.

- **Look** offers **Stone House**. Older plans keep their saved look
  and Studio lists its choices. If the plan has no look or existing style choices, starting
  a render writes the stone house look to the plan. Use **Undo (Ctrl+Z)** to remove that change.
- **Garden** controls the area in front of the house. With a supported pack you can
  turn the whole garden or individual features on and off. Your choices show in the edited
  film. In tours the pool can appear with the surrounding landscaping.
- **Plot** puts the house on its own plot. Load the outline from a KML, GeoJSON or DXF
  file, or type the four measured sides. Choose the side facing the street, then drag the
  plot or type the distances. The wall and its gate follow the outline. A DXF does not always say its unit; if the
  area looks wrong, change **Unit of the drawing**. The file is read on
  your computer and only the shape in metres and the slope are saved. PDF drawings are not
  read, and the outline does not replace the official boundary.
- **Import surroundings from a map** appears in **Plot** once you have an outline. On openstreetmap.org
  select a small area and use **Export** to save an .osm file. Open it here, drag the plot or use the arrow
  keys and turn it to match the street. **Apply** replaces nearby houses and roads, skipping the red houses.
  **Remove surroundings** clears them when you apply. The file stays local. When sharing the edited film,
  include “Map data © OpenStreetMap contributors (ODbL)”.
- **Sloping land**, in the same tab, takes the height of the land at each corner and of the
  garden. You can type a surveyor's heights as they are; a DXF that has them at the corners
  fills them in. In the edited film the garden stays level behind a retaining wall, the land
  beyond it slopes, and steps lead to the gate. The other films keep level land.
- **Room set** has 10 options for furnishing an empty room on the selected floor. Check the
  proposed placement and choose **Apply choice**. Repeat for other rooms. Studio may reject
  a set that does not fit or blocks a door.

These changes create a new plan revision and remove old outputs from the list.
Download any files you need before rendering again.

## Work with your own agent

On the **Plan** screen, under **Suggestion agents**, choose
**Claude Code** with **Opus 5.5**, **Codex** with **Astra 6.3**, or **Fable 5.2**
(through Claude Code). Sign into the official tool on
your computer and give permission to share your drawing. When you select a new JPG or PNG,
the architect agent examines it. After you enter the width and continue, the interior
designer compares layouts. If Blender is installed, the visual critic reviews a draft
frame. The proposal and final output both need your approval.

Using a model can use your account quota or incur charges.
[Connection, privacy and limits](model-agents.md)

### Control Studio from a separate client

On Windows, first run `setup-mcp.cmd`, then `start.cmd`. On macOS and Linux, run
`./start.sh --mcp --no-start`, then `./start.sh`. Open **Connect agent** and use
**Copy MCP settings** to get the settings for your MCP client. After you choose
**Enable access**, the agent can read the saved plan and suggest a route for you to review
on the map.
**Approve one render** lets the agent start one job for the current
revision. Uploading a new plan closes access. If your client uses a cloud service, it may
send plan data to its provider. [Local MCP setup](mcp.md)

## An exploration tour from the garden upstairs

On the ground floor, choose **Interior** and **Exploration tour**.
When the video is ready, use the menu below it to jump straight to a room.
**Pick from the plan** lets you open a floor and click a shot number.
Use the arrows to go to the neighbouring chapters, or **Timeline**
to download chapter names and frame ranges as JSON.

The exploration tour shows the finished home. At the entrance, the camera follows the
route in the plan. It makes a short move in each room and cuts when it changes location.
The garden, facade and any reflection pool are built in the same 3D scene. The pool is a
landscaping suggestion if there is space beside the entrance path. Its size and position
are chosen for the scene.

PlanFilm spreads up to 24 shots across the floors. Avlu has 8 chapters and runs for
22.5 seconds. With the pool enabled, it has 9 chapters and runs for 25.5 seconds.
If areas on the same floor have the same name and type, the largest is used.
Narrow passages, rooms under 6 m², areas with a short side under 2.1 m, bathrooms without
a bathtub, and areas without a safe camera move can be skipped. Individual shots are
checked against walls and some tall furniture. For a new drawing, make a draft first
and check the beginning and end of every chapter.

## A 25-second presentation from plan to living room

In the example project, select the ground floor and **Interior**. Choose
**Draft** and click **25 sec showcase tour**.
When the shot is finished, use the chapters under the video to skip to the moment you
want, or **Timeline** to download the frame numbers for each move.

| Studio control | Command-line option | End of the saved link | Frames |
| --- | --- | --- | ---: |
| **From plan to walkthrough** | `--walk` | `#1/interior/walk` | 684 + route frames |
| **Exploration tour** | `--explore` | `#1/interior/explore` | Depends on plan |
| **25 sec showcase tour** | `--showcase` | `#1/interior/showcase` | 600 |
| **15 sec villa tour** | Default | `#1/interior/tour` | 360 |
| **5 sec garden shot** | `--exterior` | `#1/interior/exterior` | 120 |

The five shots and the 6-second camera clip are saved separately for the same revision.
If you work in two tabs, the older tab cannot overwrite the newer revision. If you see
a revision warning, download your local changes as JSON and refresh the page.

```sh
python -m planfilm tour examples/avlu.json --explore --quality draft --out local/out
python -m planfilm tour examples/avlu.json --showcase --quality draft --out local/out
python -m planfilm tour examples/avlu.json --quality draft --out local/out
python -m planfilm tour examples/avlu.json --exterior --quality draft --out local/out
```

In the 25-second presentation tour, Blender builds the ground-floor drawing from the walls,
openings and furniture in the plan. The camera moves in towards the plan as the floors rise and the roof
closes from back to front. It then moves from the garden into the home. The living room
furniture appears at full size and slides 6–12 cm into place where space allows. You see
the finished room for the last 5 seconds. The camera holds still for the last 3 seconds.

Each of these five shots is a silent H.264 MP4 at 24 frames per second. Draft is 960 × 540
and high quality is 1920 × 1080. PlanFilm reads every frame to check its size and content.

The terrain, trees and flowers all share the same 3D scene in each shot. Tree positions
follow the floor boundaries, and near and far plants shift relative to one another as the
camera moves. The sky and spring garden work without an external backdrop. Separate
interior renders keep their own lighting settings.

For the garden shot, the camera descends through a 44-degree arc in front of the finished
house. Open the saved 120-frame shot by adding `#1/interior/exterior` to the editor address.
On a wide plot, make a draft to check the framing and look for plants in the way.

You can download a saved Studio route as part of its project file. The
[plan format](contract.txt) describes entry points, viewing directions and frame settings
for custom camera work.

Checks for walls, openings and cabinets follow the camera's centre. In a draft, also check
other furniture, door leaves, the lens's field of view and the outside approach.
The roof, facade, garden, trees, lights, door leaves and any reflection pool are design
illustrations. Check the plot boundaries, elevations and actual landscaping separately
against a site plan.

## Development notes

Older versions of Studio showed cards for furniture, textures, surroundings and light. Those
settings still work in a plan file and where the command line offers them. To rebuild the
card images, run `python tools/render_scene_cards.py` with Blender, FFmpeg and the material
pack installed. Use `python tools/render_catalog.py` for the garden and editor cards.

The [25-second tour production plan](tur-yapim.md) covers the shot order, tests on two
computers and acceptance criteria. The [camera motion notes](tur-hareket.md) also show how
to check the Blender scene without rendering pictures.

## Command line

Floor numbers start at zero. To make sure you render the version you reviewed, copy the
revision from `inspect` and pass it as `--revision` to `render`, `motion` or `tour`.
PlanFilm stops if the plan has changed. Leave off `--assembly` for a camera move.

```sh
python -m planfilm inspect examples/avlu.json
python -m planfilm render examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view interior --floor 0 --quality cinema --out local/out
python -m planfilm motion examples/avlu.json --view iso --assembly --quality final --out local/out
```

Run `python -m planfilm advise examples/avlu.json` for a local, read-only review.
It separates the drawing from one coordinated facade and room suggestion, explains
omissions and flags furniture a full set would replace. Add `--json` for the
[report format](contract.txt). This mode needs no model, writes no files and starts no film.

Save your drawing as `local/example.jpg` and replace 12 with its real width in metres.
The second command is optional and requires the specified vision model in Ollama.

```sh
python -m planfilm trace local/example.jpg --width 12 --out local/draft.json
python -m planfilm advise local/draft.json --image local/example.jpg --model qwen3.5:2b --rounds 2 --out local/proposal.json
```

PlanFilm can straighten suitable photos of paper drawings taken at an angle or with
shadows. When it corrects the image, `trace` saves it beside the draft as `draft-duz.png`.
Use that image with `--image` in the `advise` command so it lines up with the plan.

The [plan format](contract.txt) uses metres. Keep local project files in `local/`.
To run the tests, use `python -m unittest discover -s tests -v`.

## License

PlanFilm uses the [MIT License](../LICENSE). You can use, modify and redistribute it,
including commercially. Keep the copyright notice and license text in copies.
Third-party textures and models downloaded for the project come with their own licenses.
