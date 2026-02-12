# Blender Art-Net UV Bake

Use Blender as a lighting engine for LED panels. Scene lighting is baked onto a surface via Cycles UV baking, then sent out over Art-Net (DMX over UDP) to drive real LED hardware.

The idea: instead of using a game engine like Unity, use Blender's Cycles renderer to compute what light falls on a surface, UV-map that surface to match a physical LED panel layout, and stream the resulting pixel data as Art-Net DMX.

## How it works

A plane in the Blender scene represents the physical LED panel. The plane's UV map defines the correspondence between the 3D surface and the 2D pixel grid. Blender lights in the scene illuminate the plane just like they would any other object.

The script does the following each time it runs:

1. **UV bake** - Uses Cycles `bake(type='COMBINED')` to render all incident lighting on the plane into a texture image sized to match the LED panel (64x64 by default). This captures direct and indirect illumination, shadows, material response - everything Cycles computes.

2. **Pixel readback** - Reads the baked image pixels back as a numpy array (RGBA float, converted to 8-bit RGB).

3. **Art-Net output** - Packs the RGB pixel data into Art-Net DMX universe packets (512 bytes each, so a 64x64 RGB panel spans ~24 universes) and sends them via UDP.

The key insight is that UV baking is camera-independent. There's no render camera involved - Cycles evaluates lighting at each point on the surface directly. This means the output corresponds to what the surface "sees" regardless of any viewport or camera position.

## Usage

1. Open `script.blend` in Blender (ships with a sample scene containing a plane and lights).
2. Open the script `uv-bake.py` in Blender's text editor (or the Scripting workspace).
3. Adjust the configuration at the top of the script if needed:
   - `PANEL_WIDTH` / `PANEL_HEIGHT` - pixel dimensions of your LED panel (default 64x64)
   - `ARTNET_IP` / `ARTNET_PORT` - destination for Art-Net packets (default `127.0.0.1:6454`)
   - `UNIVERSE_START` - first Art-Net universe number
4. Run the script. It will bake the lighting and send Art-Net data.

You can move lights around in the scene, re-run the script, and see updated output on the receiving end.

## Limitations

- **Not realtime.** Cycles baking is a full render pass. Even at low sample counts (16 samples), it takes long enough to be impractical as a continuous loop. The bake call blocks Blender's main thread, so the UI freezes during each bake. This is the fundamental limitation - you can't interactively move lights and see Art-Net output update live.

- **Blocking UI.** Blender's `bpy.ops.object.bake()` is synchronous and runs on the main thread. There's no built-in way to do async or background baking from a script. This means Blender is unresponsive during each bake cycle.

- **Simplified UV-to-pixel mapping.** The `generate_led_positions()` function (an earlier approach still in the code) uses a nearest-face-centroid lookup rather than proper barycentric interpolation within UV triangles. The main bake path (`bake_object_lighting`) avoids this by letting Cycles handle the UV sampling directly.

- **Single object.** The script is hardcoded to bake a single object named "Plane". Multiple panels would need the script extended.

- **No pixel mapping flexibility.** The pixel-to-universe packing is simple linear order. Real LED panels sometimes have serpentine or other non-trivial pixel wiring that would need a remapping step.

## Possible improvements

- **EEVEE or OpenGL baking** could be significantly faster than Cycles, trading physical accuracy for speed.
- **Background rendering** via a separate Blender process or `bpy.app.timers` with incremental updates could avoid blocking the UI.
- **Lower resolution** baking with interpolation would reduce render time at the cost of spatial detail.
- **Depsgraph update handler** (`bpy.app.handlers.depsgraph_update_post`) could trigger re-bakes automatically when lights move, though the blocking issue would still apply.

## Requirements

- Blender (tested with the Cycles render engine)
- Python packages available in Blender's bundled Python: `numpy`, `socket`, `struct` (all standard/bundled)
- An Art-Net receiver on the network (or localhost) to see output
