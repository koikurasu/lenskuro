import math
import uuid
from typing import Dict, List, Any


def parse_lens_block(lens_data: Dict[str, Any], img_filename: str, img_width: int, img_height: int) -> Dict[str, Any]:
    """
    Convert chrome-lens-py line_blocks output to mokuro page format.
    
    Args:
        lens_data: Output from chrome-lens-py with 'line_blocks' key
        img_filename: Name of the image file
        img_width: Image width in pixels
        img_height: Image height in pixels
    
    Returns:
        Dictionary in mokuro page format
    """
    line_blocks = lens_data.get('line_blocks', [])
    
    mokuro_page = {
        "version": "0.2.4",
        "img_width": img_width,
        "img_height": img_height,
        "img_path": img_filename,
        "blocks": []
    }
    
    if not line_blocks:
        return mokuro_page
    
    # Group lines into blocks based on spatial proximity
    # Sort lines by Y position (top to bottom)
    sorted_lines = sorted(line_blocks, key=lambda l: l.get('geometry', {}).get('center_y', 0) * img_height)
    
    blocks = []
    current_block = []
    
    # Grouping threshold: lines within this distance are considered same block
    grouping_threshold = img_height * 0.05  # 5% of image height
    
    for i, line in enumerate(sorted_lines):
        line_geom = line.get('geometry', {})
        cy = line_geom.get('center_y', 0) * img_height
        
        if not current_block:
            current_block.append(line)
        else:
            # Check if this line is close enough to the last line in current block
            last_line_geom = current_block[-1].get('geometry', {})
            last_cy = last_line_geom.get('center_y', 0) * img_height
            
            if abs(cy - last_cy) < grouping_threshold:
                current_block.append(line)
            else:
                blocks.append(current_block)
                current_block = [line]
    
    if current_block:
        blocks.append(current_block)
    
    # Convert each block to mokuro format
    for block_lines in blocks:
        if not block_lines:
            continue
        
        # Extract line data
        lines_text = []
        lines_coords = []
        font_sizes = []
        
        all_x = []
        all_y = []
        
        # Determine if block is vertical by checking line aspect ratios
        vertical_count = 0
        for line in block_lines:
            line_geom = line.get('geometry', {})
            w = line_geom.get('width', 0) * img_width
            h = line_geom.get('height', 0) * img_height
            
            # Vertical text: width < height (aspect ratio < 0.8)
            if w > 0 and h > 0 and (w / h) < 0.8:
                vertical_count += 1
            
            font_sizes.append(h if h > w else w)
        
        # Block is vertical if majority of lines are vertical
        vertical = vertical_count > len(block_lines) / 2
        
        for line in block_lines:
            lines_text.append(line.get('text', ''))
            
            line_geom = line.get('geometry', {})
            cx = line_geom.get('center_x', 0) * img_width
            cy = line_geom.get('center_y', 0) * img_height
            w = line_geom.get('width', 0) * img_width
            h = line_geom.get('height', 0) * img_height
            rot = line_geom.get('rotation_z', 0.0) or 0.0
            
            # Calculate corner points for polygon
            cos_a = math.cos(rot)
            sin_a = math.sin(rot)
            
            corners_relative = [
                (-w / 2, -h / 2),
                (w / 2, -h / 2),
                (w / 2, h / 2),
                (-w / 2, h / 2)
            ]
            
            line_poly = []
            for dx, dy in corners_relative:
                rx = dx * cos_a - dy * sin_a
                ry = dx * sin_a + dy * cos_a
                x = cx + rx
                y = cy + ry
                
                line_poly.append([round(x, 1), round(y, 1)])
                all_x.append(x)
                all_y.append(y)
            
            lines_coords.append(line_poly)
        
        if not lines_coords:
            continue
        
        # Calculate font size as average of line heights
        font_size = int(round(sum(font_sizes) / len(font_sizes))) if font_sizes else 16
        
        # Calculate bounding box from all line coordinates
        box = [
            int(math.floor(min(all_x))),
            int(math.floor(min(all_y))),
            int(math.ceil(max(all_x))),
            int(math.ceil(max(all_y)))
        ]
        
        mokuro_page['blocks'].append({
            "box": box,
            "vertical": vertical,
            "font_size": font_size,
            "lines_coords": lines_coords,
            "lines": lines_text
        })
    
    return mokuro_page


def generate_mokuro_volume(title: str, title_uuid: str, volume_name: str, 
                           volume_json_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Generate mokuro volume data from processed pages.
    
    Args:
        title: Title of the manga series
        title_uuid: UUID for the title
        volume_name: Name of the volume
        volume_json_data: List of dicts with 'json_data' and 'filename' keys
    
    Returns:
        Dictionary in mokuro volume format
    """
    volume_data = {
        "version": "0.2.4",
        "title": title,
        "title_uuid": title_uuid,
        "volume": volume_name,
        "volume_uuid": str(uuid.uuid4()),
        "pages": []
    }
    
    for page_data in volume_json_data:
        page = parse_lens_block(
            page_data['json_data'],
            page_data['filename'],
            page_data['img_width'],
            page_data['img_height']
        )
        volume_data["pages"].append(page)
    
    return volume_data
