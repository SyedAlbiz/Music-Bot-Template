import os
import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv
import yt_dlp
import asyncio
from collections import deque
import datetime
import uuid

load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN') #Create a .env file with the token 

UPLOAD_DIR = 'uploads'

SONG_QUEUES = {}

async def search_ytdlp_async(query, ydl_options):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: _extract(query, ydl_options))

def _extract(query, ydl_options):
    with yt_dlp.YoutubeDL(ydl_options) as ydl:
        return ydl.extract_info(query, download=False)

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix='/', intents=intents)

@bot.event
async def on_ready():
    await bot.tree.sync()
    
    print(f'{bot.user} is online')

@bot.tree.command(name='playfile', description='play an uploaded audio file')
@app_commands.describe(file='upload an audio file')
async def playfile(interaction: discord.Interaction, file: discord.Attachment):
    await interaction.response.defer()

    if not file.filename.lower().endswith(('.mp3', '.wav', '.ogg', '.m4a')):
        await interaction.followup.send('Unsupported audio format.')
        return
    
    MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB

    if file.size > MAX_FILE_SIZE:
        await interaction.followup.send('File too large (max 20MB).')
        return

    if interaction.user.voice is None:
        await interaction.followup.send('You need to be in a voice channel to play music.')
        return
    voice_channel = interaction.user.voice.channel

    voice_client = interaction.guild.voice_client

    if voice_client is None:
        voice_client = await voice_channel.connect()
    elif voice_channel != voice_client.channel:
        await voice_client.move_to(voice_channel)

    guild_id = str(interaction.guild_id)
    if SONG_QUEUES.get(guild_id) is None:
        SONG_QUEUES[guild_id] = deque()

    upload_dir = UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    unique_name = f"{uuid.uuid4()}_{file.filename}"
    file_path = os.path.join(upload_dir, unique_name)
    print(str(file_path))

    await file.save(file_path)

    SONG_QUEUES[guild_id].append(("file", file_path, file.filename))

    if voice_client.is_playing() or voice_client.is_paused():
        await interaction.followup.send(f'Added to queue: {file.filename}')
    else:
        await interaction.followup.send(f'Starting playback in: {interaction.user.voice.channel.mention}')
        await play_next(voice_client, guild_id, interaction.channel)

    

@bot.tree.command(name='play', description='play a song or add it to the queue')
@app_commands.describe(song_query='search query')
async def play(interaction: discord.Interaction, song_query: str):
    await interaction.response.defer()

    if interaction.user.voice is None:
        await interaction.followup.send('You need to be in a voice channel to play music.')
        return
    voice_channel = interaction.user.voice.channel
    
    voice_client = interaction.guild.voice_client

    if voice_client is None:
        voice_client = await voice_channel.connect()
    elif voice_channel != voice_client.channel:
        await voice_client.move_to(voice_channel)

    ydl_options = {
        "format": "bestaudio[abr<=96]/bestaudio",
        "noplaylist": True,
        "youtube_include_dash_manifest": False,
        "youtube_include_hls_manifest": False,
    }

    query = 'ytsearch1: ' + song_query
    result = await search_ytdlp_async(query, ydl_options)
    songs = result.get('entries', [])

    if songs is None:
        await interaction.followup.send('No results found.')
        return
    
    first_song = songs[0]
    song_url = first_song['url']
    title = first_song.get('title', 'Untitled')
    source_type = 'url'

    guild_id = str(interaction.guild_id)
    if SONG_QUEUES.get(guild_id) is None:
        SONG_QUEUES[guild_id] = deque()

    SONG_QUEUES[guild_id].append((source_type, song_url, title))

    if voice_client.is_playing() or voice_client.is_paused():
        await interaction.followup.send(f'Added to queue: {title}')
    else:
        await interaction.followup.send(f'Starting playback in: {interaction.user.voice.channel.mention}')
        await play_next(voice_client, guild_id, interaction.channel)

@bot.tree.command(name='skip', description='Skip the current song')
async def skip(interaction: discord.Interaction):
    if interaction.guild.voice_client and (interaction.guild.voice_client.is_playing() or interaction.guild.voice_client.is_paused()):
        interaction.guild.voice_client.stop()
        await interaction.response.send_message('Skipped current song.')
    else:
        await interaction.response.send_message('No song is playing')

@bot.tree.command(name='pause', description='Pause the current song')
async def pause(interaction: discord.Interaction):
    voice_client = interaction.guild.voice_client

    if voice_client is None or voice_client.is_connected() is False:
        return await interaction.response.send_message('Not connected to a voice channel.')
    if not voice_client.is_playing():
        return await interaction.response.send_message('Nothing is playing.')
    
    voice_client.pause()
    await interaction.response.send_message('Playback paused.')

@bot.tree.command(name='resume', description='Resume the paused song')
async def resume(interaction: discord.Interaction):
    voice_client = interaction.guild.voice_client

    if voice_client is None:
        return await interaction.response.send_message('Not connected to a voice channel.')
    if not voice_client.is_paused():
        return await interaction.response.send_message('Not currently paused.')
    
    voice_client.resume()
    await interaction.response.send_message('Playback resumed.')

@bot.tree.command(name='stop', description='Stop playback and clear the queue')
async def stop(interaction: discord.Interaction):
    await interaction.response.defer()
    voice_client = interaction.guild.voice_client

    if voice_client is None:
        return await interaction.followup.send('Not connected to a voice channel.')
    
    guild_id_str = str(interaction.guild_id)
    if guild_id_str in SONG_QUEUES:
        for item in SONG_QUEUES[guild_id_str]:
            source_type, source, _ = item
            if source_type == "file" and os.path.exists(source):
                os.remove(source)
                print(str(source_type) + ' path: ' + str(source) + 'has been deleted.')
        SONG_QUEUES[guild_id_str].clear()

    if voice_client.is_playing() or voice_client.is_paused():
        voice_client.stop()
    


    await interaction.followup.send('Adios.')

    await voice_client.disconnect()

async def play_next(voice_client, guild_id, channel):
    if not SONG_QUEUES[guild_id]:
        await voice_client.disconnect()
        SONG_QUEUES[guild_id] = deque()
        return

    source_type, source, title = SONG_QUEUES[guild_id].popleft()

    if source_type == 'url':
        ffmpeg_options = {
            'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
            'options': '-vn -c:a libopus -b:a 96k',
        }

        audio_source = discord.FFmpegOpusAudio(source, **ffmpeg_options, executable='bin\\ffmpeg\\ffmpeg.exe')
    
    else:
        audio_source = discord.FFmpegOpusAudio(source, executable='bin\\ffmpeg\\ffmpeg.exe',options='-vn -c:a libopus -b:a 96k')

    def after_playing(error):
        if error:
            print(f'Error playing {title}: {error}')

        if source_type == "file" and os.path.exists(source):
            os.remove(source)
            print(str(source_type) + ' path: ' + str(source) + 'has been deleted.')
        asyncio.run_coroutine_threadsafe(play_next(voice_client, guild_id, channel), bot.loop)

    voice_client.play(audio_source, after=after_playing)
    asyncio.create_task(channel.send(f'Now playing: {title}'))


bot.run(TOKEN)