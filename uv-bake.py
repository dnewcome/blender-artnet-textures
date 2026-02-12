import bpy
import socket
import struct
import numpy as np
from mathutils import Vector

# ============================================================================
# CONFIGURATION
# ============================================================================
PANEL_WIDTH = 64
PANEL_HEIGHT = 64
ARTNET_IP = "127.0.0.1"
ARTNET_PORT = 6454
UNIVERSE_START = 0

ARTNET_HEADER = b'Art-Net\x00'
ARTNET_OPCODE = 0x5000

# ============================================================================
# ART-NET SENDER
# ============================================================================
class ArtNetSender:
    def __init__(self, ip, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ip = ip
        self.port = port
    
    def send_universe(self, universe, dmx_data):
        dmx_data = dmx_data[:512]
        length = len(dmx_data)
        
        packet = bytearray()
        packet.extend(ARTNET_HEADER)
        packet.extend(struct.pack('<H', ARTNET_OPCODE))
        packet.extend(struct.pack('>H', 14))
        packet.append(0)
        packet.append(0)
        packet.extend(struct.pack('<H', universe))
        packet.extend(struct.pack('>H', length))
        packet.extend(dmx_data)
        
        self.sock.sendto(packet, (self.ip, self.port))

# ============================================================================
# GENERATE LED POSITIONS ON OBJECT SURFACE
# ============================================================================
def generate_led_positions(obj_name, grid_x, grid_y):
    """
    Generate LED positions on an object's surface using UV mapping
    Returns a list of (world_position, normal) tuples
    """
    if obj_name not in bpy.data.objects:
        print(f"ERROR: Object '{obj_name}' not found")
        return []
    
    obj = bpy.data.objects[obj_name]
    
    if obj.type != 'MESH':
        print(f"ERROR: Object must be a mesh")
        return []
    
    mesh = obj.data
    
    # Make sure object has UVs
    if not mesh.uv_layers:
        print("Creating UV map...")
        # Switch to edit mode to unwrap
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.unwrap()
        bpy.ops.object.mode_set(mode='OBJECT')
    
    uv_layer = mesh.uv_layers.active.data
    
    # Sample UV grid
    led_positions = []
    
    for iy in range(grid_y):
        for ix in range(grid_x):
            # UV coordinate (0-1 range)
            u = ix / (grid_x - 1) if grid_x > 1 else 0.5
            v = iy / (grid_y - 1) if grid_y > 1 else 0.5
            
            # Find the face/point at this UV coordinate
            # This is simplified - a real implementation would interpolate properly
            closest_face = None
            closest_dist = float('inf')
            
            for poly in mesh.polygons:
                # Get UV coords for this polygon
                poly_uvs = []
                for loop_idx in poly.loop_indices:
                    poly_uvs.append(uv_layer[loop_idx].uv)
                
                # Check if UV point is inside this polygon (simplified centroid check)
                if len(poly_uvs) > 0:
                    center_u = sum(puv.x for puv in poly_uvs) / len(poly_uvs)
                    center_v = sum(puv.y for puv in poly_uvs) / len(poly_uvs)
                    dist = (center_u - u)**2 + (center_v - v)**2
                    
                    if dist < closest_dist:
                        closest_dist = dist
                        closest_face = poly
            
            if closest_face:
                # Get world position of face center
                face_center = obj.matrix_world @ closest_face.center
                face_normal = (obj.matrix_world.to_3x3() @ closest_face.normal).normalized()
                
                led_positions.append((face_center, face_normal))
    
    print(f"Generated {len(led_positions)} LED positions")
    return led_positions

# ============================================================================
# BAKE LIGHTING AT SPECIFIC POINTS
# ============================================================================
def sample_lighting_at_points(led_positions, obj_name):
    """
    Sample the lighting at each LED position
    This uses Cycles baking with a custom setup
    """
    print("=== SAMPLING LIGHTING AT LED POSITIONS ===")
    
    obj = bpy.data.objects[obj_name]
    scene = bpy.context.scene
    
    # We need to bake the lighting to a texture, then sample it
    # For now, let's use a simpler approach: render from multiple angles
    # and combine the results
    
    # Switch to Cycles for accurate lighting
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 32
    scene.cycles.device = 'GPU'
    
    # Create bake image
    image = bpy.data.images.new("LED_Bake", PANEL_WIDTH, PANEL_HEIGHT)
    
    # Make sure object material has image texture node for baking
    mat = obj.data.materials[0]
    nodes = mat.node_tree.nodes
    
    bake_node = None
    for node in nodes:
        if node.type == 'TEX_IMAGE' and node.name == 'BakeTarget':
            bake_node = node
            break
    
    if not bake_node:
        bake_node = nodes.new('ShaderNodeTexImage')
        bake_node.name = 'BakeTarget'
    
    bake_node.image = image
    nodes.active = bake_node
    
    # Select object
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    
    print("Baking lighting...")
    
    try:
        # Bake combined (includes all lighting, materials, etc.)
        bpy.ops.object.bake(type='COMBINED', use_clear=True)
        
        # Get pixel data
        pixels = np.array(image.pixels[:]).reshape((PANEL_HEIGHT, PANEL_WIDTH, 4))
        
        print(f"✓ Baked lighting")
        print(f"  Brightness range: {pixels.min():.3f} to {pixels.max():.3f}")
        
        return pixels
        
    except Exception as e:
        print(f"ERROR during baking: {e}")
        return None

# ============================================================================
# SIMPLER APPROACH: JUST USE UV BAKING
# ============================================================================
def bake_object_lighting(obj_name):
    """
    Bake lighting on the object surface to texture, which maps to LEDs via UV
    This is the camera-free approach
    """
    print("=== BAKING OBJECT LIGHTING ===")
    
    scene = bpy.context.scene
    obj = bpy.data.objects[obj_name]
    
    # Make sure object has UVs
    if not obj.data.uv_layers:
        print("Creating UV map...")
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.unwrap()
        bpy.ops.object.mode_set(mode='OBJECT')
    
    # Create bake image
    image_name = "LED_Bake"
    if image_name in bpy.data.images:
        image = bpy.data.images[image_name]
    else:
        image = bpy.data.images.new(image_name, PANEL_WIDTH, PANEL_HEIGHT)
    
    # Setup material for baking
    mat = obj.data.materials[0]
    nodes = mat.node_tree.nodes
    
    # Find or create bake target node
    bake_node = None
    for node in nodes:
        if node.type == 'TEX_IMAGE' and node.name == 'BakeTarget':
            bake_node = node
            break
    
    if not bake_node:
        bake_node = nodes.new('ShaderNodeTexImage')
        bake_node.name = 'BakeTarget'
        bake_node.location = (0, -400)
    
    bake_node.image = image
    nodes.active = bake_node
    
    # Select object
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    
    # Setup Cycles
    old_engine = scene.render.engine
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 16  # Lower for speed
    
    print("Baking (this will take a moment)...")
    
    try:
        # Bake!
        bpy.ops.object.bake(
            type='COMBINED',  # All lighting + materials
            use_clear=True,
            margin=0
        )
        
        # Get pixels
        pixels = np.array(image.pixels[:]).reshape((PANEL_HEIGHT, PANEL_WIDTH, 4))
        
        print(f"✓ Baked successfully")
        print(f"  Brightness: {pixels.min():.3f} to {pixels.max():.3f}")
        
        # Flip for LED order
        pixels = np.flipud(pixels)
        
        return pixels
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return None
    
    finally:
        scene.render.engine = old_engine

# ============================================================================
# SEND PIXELS
# ============================================================================
def send_pixels_to_artnet(pixels):
    if pixels is None:
        return False
    
    print("=== SENDING TO ARTNET ===")
    
    rgb_data = []
    for y in range(PANEL_HEIGHT):
        for x in range(PANEL_WIDTH):
            r = int(np.clip(pixels[y, x, 0] * 255, 0, 255))
            g = int(np.clip(pixels[y, x, 1] * 255, 0, 255))
            b = int(np.clip(pixels[y, x, 2] * 255, 0, 255))
            rgb_data.extend([r, g, b])
    
    artnet = ArtNetSender(ARTNET_IP, ARTNET_PORT)
    
    pixel_index = 0
    universe = UNIVERSE_START
    
    while pixel_index < len(rgb_data):
        chunk = rgb_data[pixel_index:pixel_index + 512]
        artnet.send_universe(universe, chunk)
        pixel_index += 512
        universe += 1
    
    print(f"✓ Sent {len(rgb_data)//3} pixels\n")
    return True

# ============================================================================
# MAIN FUNCTION
# ============================================================================
def sample_and_send():
    """Bake object lighting and send via Art-Net (NO CAMERA)"""
    pixels = bake_object_lighting("Plane")
    send_pixels_to_artnet(pixels)

# ============================================================================
# RUN
# ============================================================================
if __name__ == "__main__":
    print("\n" + "="*60)
    print("CAMERA-FREE LED SAMPLING")
    print("Samples surface lighting via UV baking")
    print("="*60 + "\n")
    
    sample_and_send()