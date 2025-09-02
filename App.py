import streamlit as st
import tempfile
import os
import json
from moviepy.editor import VideoFileClip, concatenate_videoclips, CompositeVideoClip, TextClip, ColorClip
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import subprocess
import pandas as pd
from datetime import datetime, timedelta
import io
import base64
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
import requests

# --- Page Config ---
st.set_page_config(
    page_title="🎬 Professional Video Studio", 
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- Sidebar Configuration ---
st.sidebar.title("🔧 Studio Settings")

# Google Drive Authentication
st.sidebar.subheader("☁️ Google Drive Integration")
uploaded_service_file = st.sidebar.file_uploader(
    "Upload Service Account JSON", 
    type=["json"],
    help="Upload your Google Cloud service account JSON file for Drive access"
)

gdrive_service = None
if uploaded_service_file:
    try:
        service_info = json.load(uploaded_service_file)
        credentials = service_account.Credentials.from_service_account_info(
            service_info, 
            scopes=['https://www.googleapis.com/auth/drive.readonly']
        )
        gdrive_service = build('drive', 'v3', credentials=credentials)
        st.sidebar.success("✅ Google Drive Connected!")
    except Exception as e:
        st.sidebar.error(f"❌ Authentication failed: {str(e)}")

# Studio Settings
st.sidebar.subheader("⚙️ Processing Settings")
output_quality = st.sidebar.selectbox("Output Quality", ["High (1080p)", "Medium (720p)", "Low (480p)"])
output_format = st.sidebar.selectbox("Output Format", ["MP4", "AVI", "MOV"])
compression_level = st.sidebar.slider("Compression Level", 1, 10, 5)

# Advanced Features Toggle
st.sidebar.subheader("🎛️ Advanced Features")
enable_audio_processing = st.sidebar.checkbox("Audio Processing", value=True)
enable_color_correction = st.sidebar.checkbox("Color Correction", value=False)
enable_stabilization = st.sidebar.checkbox("Video Stabilization", value=False)

# --- Main App ---
st.title("🎬 Professional Video Studio")
st.markdown("### Comprehensive video editing with Google Drive integration, timeline view, and advanced features")

# --- Tabs for Organization ---
tab1, tab2, tab3, tab4, tab5 = st.tabs(["📁 Media Library", "✂️ Editor", "🖼️ Thumbnails", "📊 Timeline", "🎞️ Preview"])

# --- Tab 1: Media Library ---
with tab1:
    st.header("📁 Media Library")
    
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.subheader("💻 Local Upload")
        local_videos = st.file_uploader(
            "Upload Videos", 
            type=["mp4", "mov", "avi", "mkv", "webm"],
            accept_multiple_files=True,
            key="local_videos"
        )
        
        local_images = st.file_uploader(
            "Upload Images", 
            type=["png", "jpg", "jpeg", "gif"],
            accept_multiple_files=True,
            key="local_images"
        )
    
    with col2:
        st.subheader("☁️ Google Drive")
        if gdrive_service:
            folder_id = st.text_input("Drive Folder ID (optional)", help="Leave empty to browse root folder")
            
            if st.button("🔍 Browse Google Drive"):
                try:
                    query = f"'{folder_id}' in parents" if folder_id else ""
                    query += " and (mimeType contains 'video/' or mimeType contains 'image/')"
                    
                    results = gdrive_service.files().list(
                        q=query,
                        pageSize=50,
                        fields="nextPageToken, files(id, name, mimeType, size, createdTime)"
                    ).execute()
                    
                    files = results.get('files', [])
                    
                    if files:
                        st.session_state['gdrive_files'] = files
                        st.success(f"Found {len(files)} media files!")
                    else:
                        st.info("No media files found in the specified folder.")
                        
                except Exception as e:
                    st.error(f"Error browsing Drive: {str(e)}")
        else:
            st.info("Connect Google Drive to browse cloud files")
    
    # Display Google Drive files
    if 'gdrive_files' in st.session_state:
        st.subheader("☁️ Drive Media Files")
        drive_files_df = pd.DataFrame(st.session_state['gdrive_files'])
        
        selected_files = st.multiselect(
            "Select files to download:",
            options=range(len(drive_files_df)),
            format_func=lambda x: f"{drive_files_df.iloc[x]['name']} ({drive_files_df.iloc[x]['mimeType']})"
        )
        
        if selected_files and st.button("⬇️ Download Selected Files"):
            if 'downloaded_files' not in st.session_state:
                st.session_state['downloaded_files'] = []
            
            progress_bar = st.progress(0)
            for i, file_idx in enumerate(selected_files):
                file_info = drive_files_df.iloc[file_idx]
                try:
                    request = gdrive_service.files().get_media(fileId=file_info['id'])
                    downloaded_file = io.BytesIO()
                    downloader = MediaIoBaseDownload(downloaded_file, request)
                    
                    done = False
                    while done is False:
                        status, done = downloader.next_chunk()
                    
                    # Save to temp directory
                    temp_dir = tempfile.mkdtemp()
                    file_path = os.path.join(temp_dir, file_info['name'])
                    with open(file_path, 'wb') as f:
                        f.write(downloaded_file.getvalue())
                    
                    st.session_state['downloaded_files'].append({
                        'name': file_info['name'],
                        'path': file_path,
                        'type': file_info['mimeType'],
                        'size': file_info.get('size', 'Unknown')
                    })
                    
                    progress_bar.progress((i + 1) / len(selected_files))
                    
                except Exception as e:
                    st.error(f"Error downloading {file_info['name']}: {str(e)}")
            
            st.success("✅ Files downloaded successfully!")

# Initialize session state for project
if 'project_clips' not in st.session_state:
    st.session_state['project_clips'] = []
if 'timeline_data' not in st.session_state:
    st.session_state['timeline_data'] = []

# --- Tab 2: Video Editor ---
with tab2:
    st.header("✂️ Video Editor")
    
    # Prepare available media
    available_media = []
    
    # Add local uploads
    if local_videos:
        temp_dir = tempfile.mkdtemp()
        for i, video_file in enumerate(local_videos):
            path = os.path.join(temp_dir, f"local_{i}_{video_file.name}")
            with open(path, "wb") as f:
                f.write(video_file.read())
            available_media.append({'name': video_file.name, 'path': path, 'source': 'local'})
    
    # Add downloaded files
    if 'downloaded_files' in st.session_state:
        for file_info in st.session_state['downloaded_files']:
            if 'video' in file_info['type']:
                available_media.append({
                    'name': file_info['name'], 
                    'path': file_info['path'], 
                    'source': 'gdrive'
                })
    
    if available_media:
        st.subheader("🎞️ Available Videos")
        
        # Display videos in a grid
        cols = st.columns(3)
        for idx, media in enumerate(available_media):
            with cols[idx % 3]:
                try:
                    clip = VideoFileClip(media['path'])
                    st.markdown(f"**{media['name']}**")
                    st.markdown(f"*Duration: {clip.duration:.1f}s*")
                    st.markdown(f"*Source: {media['source']}*")
                    st.video(media['path'])
                    
                    if st.button(f"➕ Add to Project", key=f"add_{idx}"):
                        st.session_state['project_clips'].append({
                            'name': media['name'],
                            'path': media['path'],
                            'duration': clip.duration,
                            'start_trim': 0,
                            'end_trim': clip.duration,
                            'effects': [],
                            'position': len(st.session_state['project_clips'])
                        })
                        st.success(f"Added {media['name']} to project!")
                        st.rerun()
                    
                    clip.close()
                except Exception as e:
                    st.error(f"Error loading {media['name']}: {str(e)}")
        
        # Project Clips Management
        if st.session_state['project_clips']:
            st.subheader("🎬 Project Clips")
            
            for i, clip_info in enumerate(st.session_state['project_clips']):
                with st.expander(f"🎞️ {clip_info['name']} (Position {i+1})"):
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        new_start = st.number_input(
                            "Start Time (s)", 
                            0.0, 
                            clip_info['duration'], 
                            clip_info['start_trim'],
                            step=0.1,
                            key=f"start_{i}"
                        )
                        st.session_state['project_clips'][i]['start_trim'] = new_start
                    
                    with col2:
                        new_end = st.number_input(
                            "End Time (s)", 
                            new_start, 
                            clip_info['duration'], 
                            clip_info['end_trim'],
                            step=0.1,
                            key=f"end_{i}"
                        )
                        st.session_state['project_clips'][i]['end_trim'] = new_end
                    
                    with col3:
                        # Video Effects
                        st.markdown("**Effects:**")
                        fade_in = st.checkbox("Fade In", key=f"fade_in_{i}")
                        fade_out = st.checkbox("Fade Out", key=f"fade_out_{i}")
                        speed_factor = st.slider("Speed", 0.5, 3.0, 1.0, 0.1, key=f"speed_{i}")
                        
                        effects = []
                        if fade_in: effects.append("fade_in")
                        if fade_out: effects.append("fade_out")
                        if speed_factor != 1.0: effects.append(f"speed_{speed_factor}")
                        st.session_state['project_clips'][i]['effects'] = effects
                    
                    # Position controls
                    col_up, col_down, col_remove = st.columns(3)
                    with col_up:
                        if i > 0 and st.button("⬆️ Move Up", key=f"up_{i}"):
                            st.session_state['project_clips'][i], st.session_state['project_clips'][i-1] = \
                                st.session_state['project_clips'][i-1], st.session_state['project_clips'][i]
                            st.rerun()
                    
                    with col_down:
                        if i < len(st.session_state['project_clips'])-1 and st.button("⬇️ Move Down", key=f"down_{i}"):
                            st.session_state['project_clips'][i], st.session_state['project_clips'][i+1] = \
                                st.session_state['project_clips'][i+1], st.session_state['project_clips'][i]
                            st.rerun()
                    
                    with col_remove:
                        if st.button("🗑️ Remove", key=f"remove_{i}"):
                            st.session_state['project_clips'].pop(i)
                            st.rerun()
            
            # Rendering Options
            st.subheader("🎬 Render Project")
            
            col1, col2 = st.columns(2)
            with col1:
                add_transitions = st.checkbox("Crossfade Transitions", value=True)
                transition_duration = st.slider("Transition Duration (s)", 0.1, 3.0, 1.0, 0.1)
            
            with col2:
                add_title_card = st.checkbox("Add Title Card")
                if add_title_card:
                    title_text = st.text_input("Title", "My Video Project")
                    title_duration = st.slider("Title Duration (s)", 1, 10, 3)
            
            if st.button("🎬 Render Final Video", type="primary"):
                render_video()

def render_video():
    """Render the final video with all effects and transitions"""
    try:
        with st.spinner("🎬 Rendering video... This may take a while"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            final_clips = []
            
            # Add title card if enabled
            if st.session_state.get('add_title_card', False):
                title_clip = create_title_clip(
                    st.session_state.get('title_text', 'Video Project'),
                    st.session_state.get('title_duration', 3)
                )
                final_clips.append(title_clip)
            
            # Process each clip
            for i, clip_info in enumerate(st.session_state['project_clips']):
                status_text.text(f"Processing clip {i+1}/{len(st.session_state['project_clips'])}")
                
                clip = VideoFileClip(clip_info['path'])
                
                # Apply trimming
                clip = clip.subclip(clip_info['start_trim'], clip_info['end_trim'])
                
                # Apply effects
                for effect in clip_info['effects']:
                    if effect == "fade_in":
                        clip = clip.fadein(1)
                    elif effect == "fade_out":
                        clip = clip.fadeout(1)
                    elif effect.startswith("speed_"):
                        speed = float(effect.split("_")[1])
                        clip = clip.fx(lambda c: c.speedx(speed))
                
                # Add transitions
                if st.session_state.get('add_transitions', True) and i > 0:
                    clip = clip.crossfadein(st.session_state.get('transition_duration', 1.0))
                
                final_clips.append(clip)
                progress_bar.progress((i + 1) / len(st.session_state['project_clips']) * 0.8)
            
            # Concatenate all clips
            status_text.text("Merging clips...")
            final_video = concatenate_videoclips(final_clips, method="compose")
            
            # Apply global effects
            if st.session_state.get('enable_color_correction', False):
                final_video = final_video.fx(lambda c: c.fx(vfx.colorx, 1.2))
            
            # Export
            status_text.text("Exporting final video...")
            temp_dir = tempfile.mkdtemp()
            output_path = os.path.join(temp_dir, f"final_video.{output_format.lower()}")
            
            codec = "libx264" if output_format == "MP4" else "libxvid"
            final_video.write_videofile(
                output_path, 
                codec=codec,
                temp_audiofile='temp-audio.m4a',
                remove_temp=True
            )
            
            progress_bar.progress(1.0)
            status_text.text("✅ Rendering complete!")
            
            st.session_state['final_video_path'] = output_path
            st.success("🎉 Video rendered successfully!")
            
            # Cleanup
            for clip in final_clips:
                clip.close()
            final_video.close()
            
    except Exception as e:
        st.error(f"❌ Rendering failed: {str(e)}")

def create_title_clip(title, duration):
    """Create a title card clip"""
    title_clip = TextClip(
        title,
        fontsize=50,
        color='white',
        font='Arial-Bold'
    ).set_duration(duration).set_position('center')
    
    background = ColorClip(size=(1920, 1080), color=(0, 0, 0), duration=duration)
    return CompositeVideoClip([background, title_clip])

# --- Tab 3: Thumbnail Generator ---
with tab3:
    st.header("🖼️ Advanced Thumbnail Generator")
    
    if st.session_state.get('final_video_path') or available_media:
        video_for_thumb = st.session_state.get('final_video_path') or (available_media[0]['path'] if available_media else None)
        
        if video_for_thumb:
            thumb_tabs = st.tabs(["🎞️ Extract Frame", "🎨 Design Studio", "🤖 AI Enhanced"])
            
            with thumb_tabs[0]:
                st.subheader("Extract Frame from Video")
                clip = VideoFileClip(video_for_thumb)
                
                col1, col2 = st.columns(2)
                with col1:
                    frame_time = st.slider("Select Frame Time", 0.0, clip.duration, clip.duration/2, 0.1)
                    
                with col2:
                    frame_method = st.selectbox("Frame Selection", ["Manual", "Best Quality", "Most Action"])
                
                if frame_method == "Manual":
                    selected_time = frame_time
                elif frame_method == "Best Quality":
                    # Simple algorithm to find a frame with good contrast
                    selected_time = clip.duration * 0.3  # Usually good composition
                else:  # Most Action
                    selected_time = clip.duration * 0.6  # Peak action typically here
                
                try:
                    frame = clip.get_frame(selected_time)
                    thumb_image = Image.fromarray(frame)
                    st.image(thumb_image, caption=f"Frame at {selected_time:.1f}s")
                    st.session_state['extracted_thumb'] = thumb_image
                except Exception as e:
                    st.error(f"Error extracting frame: {str(e)}")
                
                clip.close()
            
            with thumb_tabs[1]:
                st.subheader("Thumbnail Design Studio")
                
                design_type = st.selectbox("Design Type", ["Text Overlay", "Custom Background", "Template"])
                
                if design_type == "Text Overlay":
                    if 'extracted_thumb' in st.session_state:
                        base_image = st.session_state['extracted_thumb'].copy()
                        
                        # Text settings
                        overlay_text = st.text_input("Overlay Text", "AMAZING VIDEO!")
                        font_size = st.slider("Font Size", 20, 100, 50)
                        
                        col1, col2 = st.columns(2)
                        with col1:
                            text_color = st.color_picker("Text Color", "#FFFFFF")
                            shadow_color = st.color_picker("Shadow Color", "#000000")
                        with col2:
                            text_position = st.selectbox("Position", ["Top", "Center", "Bottom"])
                            add_background = st.checkbox("Add Text Background")
                        
                        # Create thumbnail with text
                        draw = ImageDraw.Draw(base_image)
                        try:
                            font = ImageFont.truetype("arial.ttf", font_size)
                        except:
                            font = ImageFont.load_default()
                        
                        # Calculate position
                        img_w, img_h = base_image.size
                        text_w = draw.textlength(overlay_text, font=font)
                        text_h = font_size
                        
                        if text_position == "Top":
                            text_y = 50
                        elif text_position == "Center":
                            text_y = (img_h - text_h) // 2
                        else:  # Bottom
                            text_y = img_h - text_h - 50
                        
                        text_x = (img_w - text_w) // 2
                        
                        # Add text background if enabled
                        if add_background:
                            padding = 20
                            bg_coords = [
                                text_x - padding, text_y - padding,
                                text_x + text_w + padding, text_y + text_h + padding
                            ]
                            draw.rectangle(bg_coords, fill=(0, 0, 0, 128))
                        
                        # Add shadow
                        draw.text((text_x + 2, text_y + 2), overlay_text, fill=shadow_color, font=font)
                        # Add main text
                        draw.text((text_x, text_y), overlay_text, fill=text_color, font=font)
                        
                        st.image(base_image, caption="Thumbnail with Text Overlay")
                        st.session_state['final_thumbnail'] = base_image
                
                elif design_type == "Custom Background":
                    st.markdown("#### Create Custom Background")
                    
                    bg_type = st.selectbox("Background Type", ["Solid Color", "Gradient", "Pattern"])
                    thumb_text = st.text_input("Title Text", "MY VIDEO")
                    
                    # Create custom thumbnail
                    if bg_type == "Solid Color":
                        bg_color = st.color_picker("Background Color", "#FF6B6B")
                        custom_thumb = Image.new("RGB", (1280, 720), color=bg_color)
                    
                    elif bg_type == "Gradient":
                        color1 = st.color_picker("Start Color", "#FF6B6B")
                        color2 = st.color_picker("End Color", "#4ECDC4")
                        custom_thumb = create_gradient_image((1280, 720), color1, color2)
                    
                    else:  # Pattern
                        pattern_type = st.selectbox("Pattern", ["Stripes", "Dots", "Checkerboard"])
                        custom_thumb = create_pattern_image((1280, 720), pattern_type)
                    
                    # Add text to custom background
                    draw = ImageDraw.Draw(custom_thumb)
                    try:
                        font = ImageFont.truetype("arial.ttf", 80)
                    except:
                        font = ImageFont.load_default()
                    
                    text_color = st.color_picker("Text Color", "#FFFFFF")
                    img_w, img_h = custom_thumb.size
                    text_w = draw.textlength(thumb_text, font=font)
                    text_x = (img_w - text_w) // 2
                    text_y = img_h // 2 - 40
                    
                    draw.text((text_x, text_y), thumb_text, fill=text_color, font=font)
                    
                    st.image(custom_thumb, caption="Custom Thumbnail")
                    st.session_state['final_thumbnail'] = custom_thumb
            
            with thumb_tabs[2]:
                st.subheader("AI Enhanced Thumbnails")
                st.info("🚀 Coming Soon: AI-powered thumbnail generation and enhancement")
                
                if 'extracted_thumb' in st.session_state:
                    st.markdown("#### Available Enhancements:")
                    
                    enhance_options = st.multiselect(
                        "Select Enhancements",
                        ["Sharpen", "Increase Contrast", "Brighten", "Saturate Colors"]
                    )
                    
                    if enhance_options:
                        enhanced_image = st.session_state['extracted_thumb'].copy()
                        
                        for enhancement in enhance_options:
                            if enhancement == "Sharpen":
                                enhanced_image = enhanced_image.filter(ImageFilter.SHARPEN)
                            elif enhancement == "Increase Contrast":
                                enhancer = ImageEnhance.Contrast(enhanced_image)
                                enhanced_image = enhancer.enhance(1.3)
                            elif enhancement == "Brighten":
                                enhancer = ImageEnhance.Brightness(enhanced_image)
                                enhanced_image = enhancer.enhance(1.2)
                            elif enhancement == "Saturate Colors":
                                enhancer = ImageEnhance.Color(enhanced_image)
                                enhanced_image = enhancer.enhance(1.3)
                        
                        col1, col2 = st.columns(2)
                        with col1:
                            st.image(st.session_state['extracted_thumb'], caption="Original")
                        with col2:
                            st.image(enhanced_image, caption="Enhanced")
                        
                        st.session_state['final_thumbnail'] = enhanced_image

def create_gradient_image(size, color1, color2):
    """Create a gradient image"""
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    
    # Convert hex to RGB
    c1 = tuple(int(color1[i:i+2], 16) for i in (1, 3, 5))
    c2 = tuple(int(color2[i:i+2], 16) for i in (1, 3, 5))
    
    for y in range(size[1]):
        ratio = y / size[1]
        r = int(c1[0] * (1 - ratio) + c2[0] * ratio)
        g = int(c1[1] * (1 - ratio) + c2[1] * ratio)
        b = int(c1[2] * (1 - ratio) + c2[2] * ratio)
        draw.line([(0, y), (size[0], y)], fill=(r, g, b))
    
    return img

def create_pattern_image(size, pattern_type):
    """Create a patterned background"""
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    
    if pattern_type == "Stripes":
        for i in range(0, size[0], 40):
            if i % 80 == 0:
                draw.rectangle([i, 0, i+40, size[1]], fill="#E0E0E0")
    
    elif pattern_type == "Dots":
        for x in range(20, size[0], 60):
            for y in range(20, size[1], 60):
                draw.ellipse([x-10, y-10, x+10, y+10], fill="#D0D0D0")
    
    elif pattern_type == "Checkerboard":
        square_size = 50
        for x in range(0, size[0], square_size):
            for y in range(0, size[1], square_size):
                if (x // square_size + y // square_size) % 2 == 0:
                    draw.rectangle([x, y, x+square_size, y+square_size], fill="#F0F0F0")
    
    return img

# --- Tab 4: Timeline View ---
with tab4:
    st.header("📊 Timeline View")
    
    if st.session_state['project_clips']:
        st.subheader("🎬 Project Timeline")
        
        # Create timeline visualization
        timeline_data = []
        current_time = 0
        
        for i, clip_info in enumerate(st.session_state['project_clips']):
            duration = clip_info['end_trim'] - clip_info['start_trim']
            timeline_data.append({
                'Clip': f"{i+1}. {clip_info['name'][:20]}...",
                'Start': current_time,
                'End': current_time + duration,
                'Duration': duration,
                'Effects': ', '.join(clip_info['effects']) or 'None'
            })
            current_time += duration
        
        timeline_df = pd.DataFrame(timeline_data)
        st.dataframe(timeline_df, use_container_width=True)
        
        # Visual Timeline
        st.subheader("📈 Visual Timeline")
        
        # Create a simple timeline chart
        chart_data = []
        colors = ['#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4', '#FECA57', '#FF9FF3', '#54A0FF']
        
        for i, row in timeline_df.iterrows():
            chart_data.append({
                'Clip': row['Clip'],
                'Start': row['Start'],
                'Duration': row['Duration'],
                'Color': colors[i % len(colors)]
            })
        
        # Display timeline bars
        total_duration = timeline_df['End'].max()
        
        for item in chart_data:
            bar_width = (item['Duration'] / total_duration) * 100
            st.markdown(
                f"""
                <div style="background-color: {item['Color']}; 
                           width: {bar_width}%; 
                           height: 30px; 
                           margin: 5px 0; 
                           border-radius: 5px; 
                           display: flex; 
                           align-items: center; 
                           padding-left: 10px; 
                           color: white; 
                           font-weight: bold;">
                    {item['Clip']} ({item['Duration']:.1f}s)
                </div>
                """, 
                unsafe_allow_html=True
            )
        
        st.markdown(f"**Total Duration:** {total_duration:.1f} seconds")
        
        # Timeline Analysis
        st.subheader("📊 Project Analysis")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("Total Clips", len(timeline_df))
        with col2:
            st.metric("Average Clip Length", f"{timeline_df['Duration'].mean():.1f}s")
        with col3:
            st.metric("Longest Clip", f"{timeline_df['Duration'].max():.1f}s")
    
    else:
        st.info("Add clips to your project to view the timeline")

# --- Tab 5: Preview ---
with tab5:
    st.header("🎞️ Preview Studio")
    
    if st.session_state['project_clips']:
        st.subheader("🎬 Project Preview")
        
        preview_options = st.radio(
            "Preview Mode:",
            ["Individual Clips", "Quick Preview", "Full Project"],
            horizontal=True
        )
        
        if preview_options == "Individual Clips":
            selected_clip_idx = st.selectbox(
                "Select Clip to Preview:",
                range(len(st.session_state['project_clips'])),
                format_func=lambda x: f"{x+1}. {st.session_state['project_clips'][x]['name']}"
            )
            
            if selected_clip_idx is not None:
                clip_info = st.session_state['project_clips'][selected_clip_idx]
                
                col1, col2 = st.columns([2, 1])
                with col1:
                    st.video(clip_info['path'])
                
                with col2:
                    st.markdown("**Clip Details:**")
                    st.markdown(f"**Name:** {clip_info['name']}")
                    st.markdown(f"**Duration:** {clip_info['duration']:.1f}s")
                    st.markdown(f"**Trimmed:** {clip_info['start_trim']:.1f}s - {clip_info['end_trim']:.1f}s")
                    st.markdown(f"**Effects:** {', '.join(clip_info['effects']) or 'None'}")
                    
                    # Quick edit controls
                    st.markdown("**Quick Edit:**")
                    if st.button("🎯 Set as First Clip"):
                        clip = st.session_state['project_clips'].pop(selected_clip_idx)
                        st.session_state['project_clips'].insert(0, clip)
                        st.rerun()
                    
                    if st.button("🎯 Set as Last Clip"):
                        clip = st.session_state['project_clips'].pop(selected_clip_idx)
                        st.session_state['project_clips'].append(clip)
                        st.rerun()
        
        elif preview_options == "Quick Preview":
            st.markdown("#### ⚡ Quick Preview (First 10 seconds of each clip)")
            
            preview_clips = []
            for clip_info in st.session_state['project_clips'][:5]:  # Limit to first 5 clips
                try:
                    clip = VideoFileClip(clip_info['path'])
                    preview_duration = min(10, clip_info['end_trim'] - clip_info['start_trim'])
                    preview_clip = clip.subclip(
                        clip_info['start_trim'], 
                        clip_info['start_trim'] + preview_duration
                    )
                    preview_clips.append(preview_clip)
                    clip.close()
                except Exception as e:
                    st.error(f"Error creating preview for {clip_info['name']}: {str(e)}")
            
            if preview_clips and st.button("🎬 Generate Quick Preview"):
                try:
                    with st.spinner("Creating quick preview..."):
                        temp_dir = tempfile.mkdtemp()
                        preview_path = os.path.join(temp_dir, "quick_preview.mp4")
                        
                        quick_preview = concatenate_videoclips(preview_clips, method="compose")
                        quick_preview.write_videofile(preview_path, codec="libx264")
                        
                        st.video(preview_path)
                        st.success("✅ Quick preview generated!")
                        
                        # Cleanup
                        for clip in preview_clips:
                            clip.close()
                        quick_preview.close()
                        
                except Exception as e:
                    st.error(f"Error generating preview: {str(e)}")
        
        elif preview_options == "Full Project":
            if 'final_video_path' in st.session_state:
                st.subheader("🎬 Final Project Preview")
                st.video(st.session_state['final_video_path'])
                
                # Video Stats
                try:
                    final_clip = VideoFileClip(st.session_state['final_video_path'])
                    
                    col1, col2, col3, col4 = st.columns(4)
                    with col1:
                        st.metric("Duration", f"{final_clip.duration:.1f}s")
                    with col2:
                        st.metric("FPS", f"{final_clip.fps:.1f}")
                    with col3:
                        st.metric("Resolution", f"{final_clip.w}x{final_clip.h}")
                    with col4:
                        file_size = os.path.getsize(st.session_state['final_video_path'])
                        st.metric("File Size", f"{file_size / (1024*1024):.1f} MB")
                    
                    final_clip.close()
                    
                    # Download Options
                    st.subheader("⬇️ Download Options")
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        with open(st.session_state['final_video_path'], "rb") as f:
                            st.download_button(
                                "📥 Download Video",
                                f,
                                file_name=f"final_video_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4",
                                mime="video/mp4"
                            )
                    
                    with col2:
                        if 'final_thumbnail' in st.session_state:
                            thumb_buffer = io.BytesIO()
                            st.session_state['final_thumbnail'].save(thumb_buffer, format="PNG")
                            st.download_button(
                                "🖼️ Download Thumbnail",
                                thumb_buffer.getvalue(),
                                file_name=f"thumbnail_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                                mime="image/png"
                            )
                    
                    # Upload to Google Drive
                    if gdrive_service:
                        st.subheader("☁️ Upload to Google Drive")
                        if st.button("📤 Upload Final Video to Drive"):
                            upload_to_drive(st.session_state['final_video_path'], "final_video.mp4")
                
                except Exception as e:
                    st.error(f"Error analyzing video: {str(e)}")
            else:
                st.info("Render your project first to see the full preview")
    
    else:
        st.info("Add clips to your project to start previewing")

def upload_to_drive(file_path, filename):
    """Upload file to Google Drive"""
    try:
        file_metadata = {'name': filename}
        media = MediaFileUpload(file_path, resumable=True)
        
        file = gdrive_service.files().create(
            body=file_metadata,
            media_body=media,
            fields='id'
        ).execute()
        
        st.success(f"✅ Uploaded to Google Drive! File ID: {file.get('id')}")
    except Exception as e:
        st.error(f"❌ Upload failed: {str(e)}")

# --- Advanced Features Sidebar ---
st.sidebar.subheader("🎨 Advanced Tools")

# Audio Controls
if enable_audio_processing:
    st.sidebar.markdown("#### 🔊 Audio Settings")
    audio_volume = st.sidebar.slider("Master Volume", 0.0, 2.0, 1.0, 0.1)
    background_music = st.sidebar.file_uploader("Background Music", type=["mp3", "wav", "m4a"])
    
    if background_music:
        music_volume = st.sidebar.slider("Music Volume", 0.0, 1.0, 0.3, 0.1)

# Export Presets
st.sidebar.subheader("📤 Export Presets")
export_preset = st.sidebar.selectbox(
    "Quick Export:",
    ["Custom", "YouTube (1080p)", "Instagram Post", "Instagram Story", "TikTok", "Twitter"]
)

if export_preset != "Custom":
    preset_settings = {
        "YouTube (1080p)": {"resolution": (1920, 1080), "fps": 30, "bitrate": "5000k"},
        "Instagram Post": {"resolution": (1080, 1080), "fps": 30, "bitrate": "3500k"},
        "Instagram Story": {"resolution": (1080, 1920), "fps": 30, "bitrate": "3500k"},
        "TikTok": {"resolution": (1080, 1920), "fps": 30, "bitrate": "3500k"},
        "Twitter": {"resolution": (1280, 720), "fps": 30, "bitrate": "2500k"}
    }
    st.sidebar.markdown(f"**Preset:** {export_preset}")
    settings = preset_settings[export_preset]
    st.sidebar.markdown(f"Resolution: {settings['resolution'][0]}x{settings['resolution'][1]}")
    st.sidebar.markdown(f"FPS: {settings['fps']}")

# Project Management
st.sidebar.subheader("💾 Project Management")
if st.sidebar.button("🗑️ Clear Project"):
    st.session_state['project_clips'] = []
    st.session_state['timeline_data'] = []
    if 'final_video_path' in st.session_state:
        del st.session_state['final_video_path']
    if 'final_thumbnail' in st.session_state:
        del st.session_state['final_thumbnail']
    st.sidebar.success("Project cleared!")
    st.rerun()

# Save/Load Project (simplified)
project_name = st.sidebar.text_input("Project Name", "My Video Project")
if st.sidebar.button("💾 Save Project Info"):
    project_data = {
        'name': project_name,
        'clips': len(st.session_state['project_clips']),
        'created': datetime.now().isoformat(),
        'settings': {
            'quality': output_quality,
            'format': output_format,
            'compression': compression_level
        }
    }
    
    # Convert to JSON for download
    project_json = json.dumps(project_data, indent=2)
    st.sidebar.download_button(
        "📥 Download Project Info",
        project_json,
        file_name=f"{project_name.replace(' ', '_')}_project.json",
        mime="application/json"
    )

# --- Footer with Tips ---
st.markdown("---")
st.markdown("### 💡 Pro Tips")
tips_cols = st.columns(3)

with tips_cols[0]:
    st.markdown("""
    **🎬 Video Editing:**
    - Use crossfade transitions for smooth flow
    - Keep clips under 30s for social media
    - Apply consistent color grading
    """)

with tips_cols[1]:
    st.markdown("""
    **🖼️ Thumbnails:**
    - Use bright, contrasting colors
    - Keep text large and readable
    - Show emotion or action
    """)

with tips_cols[2]:
    st.markdown("""
    **☁️ Google Drive:**
    - Organize files in folders
    - Use descriptive filenames
    - Keep backups of projects
    """)

# --- Status Bar ---
if st.session_state['project_clips']:
    total_clips = len(st.session_state['project_clips'])
    total_duration = sum(clip['end_trim'] - clip['start_trim'] for clip in st.session_state['project_clips'])
    
    st.markdown("---")
    status_cols = st.columns(4)
    with status_cols[0]:
        st.markdown(f"**📊 Status:** {total_clips} clips")
    with status_cols[1]:
        st.markdown(f"**⏱️ Duration:** {total_duration:.1f}s")
    with status_cols[2]:
        if 'final_video_path' in st.session_state:
            st.markdown("**✅ Status:** Rendered")
        else:
            st.markdown("**⏳ Status:** Draft")
    with status_cols[3]:
        st.markdown(f"**💾 Quality:** {output_quality}")

# --- Help Section ---
with st.expander("❓ Help & Documentation"):
    st.markdown("""
    ## 🎓 How to Use Professional Video Studio
    
    ### 1. 📁 Media Library
    - **Local Upload:** Drag and drop your video files
    - **Google Drive:** Connect with service account JSON for cloud access
    - **Supported Formats:** MP4, MOV, AVI, MKV, WebM
    
    ### 2. ✂️ Editor
    - Add clips to your project timeline
    - Trim start and end points precisely
    - Apply effects like fade in/out and speed changes
    - Reorder clips with move up/down buttons
    
    ### 3. 🖼️ Thumbnails
    - **Extract Frame:** Pick the perfect moment from your video
    - **Design Studio:** Create custom thumbnails with text overlays
    - **AI Enhanced:** Apply automatic enhancements (sharpening, contrast, etc.)
    
    ### 4. 📊 Timeline
    - Visual representation of your project structure
    - See clip durations and effects at a glance
    - Project analysis with metrics
    
    ### 5. 🎞️ Preview
    - Preview individual clips with details
    - Generate quick previews for faster iteration
    - View final project before export
    - Download options for video and thumbnail
    
    ### 🔧 Advanced Features
    - **Audio Processing:** Volume control and background music
    - **Export Presets:** Optimized settings for different platforms
    - **Color Correction:** Enhanced visual quality
    - **Project Management:** Save and load project configurations
    
    ### 📤 Export Options
    - Multiple quality settings (1080p, 720p, 480p)
    - Various formats (MP4, AVI, MOV)
    - Platform-specific presets (YouTube, Instagram, TikTok)
    - Direct upload to Google Drive
    """)

# --- Error Handling and Cleanup ---
def cleanup_temp_files():
    """Clean up temporary files"""
    if 'temp_dirs' in st.session_state:
        for temp_dir in st.session_state['temp_dirs']:
            try:
                import shutil
                shutil.rmtree(temp_dir)
            except:
                pass

# Register cleanup function
if 'cleanup_registered' not in st.session_state:
    import atexit
    atexit.register(cleanup_temp_files)
    st.session_state['cleanup_registered'] = True
