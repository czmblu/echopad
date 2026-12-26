# Echo: what you can say

[← Back to Echo](README.md)

Start with **"Hey Echo"**, wait for the chime, then speak. Echo understands keywords, not exact sentences, so "set a timer for five minutes", "timer five minutes" and "five minute timer" all work. Echo answers in English. With the `large-v3-turbo` model on an NVIDIA GPU (`whisper_gpu` in the [README](README.md)) the most common commands can also be said in Italian.

## Time, timers and calendar

| Say | |
|---|---|
| "What time is it?", "What's the date?", "What day is it?", "What week is it?" | |
| "Time in Tokyo" | world clock |
| "How long until Christmas / new year / the weekend?" | |
| "Set a timer for 10 minutes", "How long is left?", "Cancel the timer" | |
| "Set an alarm for 7", "Loud alarm at 6:30", "Alarm every weekday at 7" | repeating and priority alarms |
| "What alarms do I have?", "Cancel the alarm", "Cancel the 8 o'clock alarm", "Cancel all alarms" | with several alarms, "cancel the alarm" removes only the next one |
| "Remind me at 6 pm to call mum", "Remind me tomorrow at 9 to …", "What are my reminders?" | |
| "Add dentist on Friday at 5 pm", "What's on today / tomorrow / this week?", "What's next?" | agenda |
| "Shut down in 30 minutes", "When will you shut down?", "Cancel the shutdown" | |

## Weather

"What's the weather?", "Will it rain?", "Weather tomorrow", "What's the weather on Saturday?", "Temperature outside", "When is sunset?", "Which day is the warmest this week?"

## Music and sound

| Say | |
|---|---|
| "Play music", "Start music", "Music on", "Pause", "Next song", "Previous song", "Restart the song", "What's playing?" | |
| "Skip forward 30 seconds", "Go back 10 seconds", "Shuffle", "Repeat" | |
| "Play a random playlist", "Play something" | |
| "Volume up / down", "Set the volume to 40", "What's the volume?", "Mute", "Unmute" | |
| "Mute Discord", "Deafen", "Leave the call" | with your Discord shortcuts set in EchoPad |

## Your PC

| Say | |
|---|---|
| "Report" | a short briefing: notifications, temperatures, what's next |
| "CPU temperature", "GPU temperature", "Temperatures", "CPU usage", "GPU usage", "VRAM", "GPU power", "Fans" | |
| "How much RAM?", "Disk space", "What's using the CPU / memory?", "How many processes?", "Uptime", "System info", "Specs" | |
| "Battery status", "Headphones battery", "Mouse battery" | |
| "Internet", "What's my IP?", "Any updates?" | |
| "Open Firefox / Discord / Signal / Steam / files / terminal / calculator / OBS / music", "Close Discord / Signal" | |
| "Open Krita", "Launch Telegram", "Close GIMP", "Quit Telegram" | any app in your menu, by name; Echo says so when it can't find it |
| "Launch Terraria", "Play a random game", "What games do I have?" | Steam games by name |
| "Switch to Firefox", "Maximise", "Minimise", "Minimise everything except Discord", "Show the desktop", "Which window is open?" | |
| "Brightness 30", "Screenshot", "Lock", "Empty the trash" | monitor brightness needs DDC/CI |
| "Type hello", "Press enter", "Read the clipboard" | |
| "Restart the PC", "Shut down" | asks for confirmation |
| "Put the PC to sleep" | asks for confirmation (an unclear "sleep" is ignored) |
| "Do not disturb on / off", "Any messages?" | desktop notifications |

## OBS

"Start recording", "Stop recording", "Am I recording?", "Clip that" (last 30 s), "Clip the level" (last 5 minutes), "Start the replay buffer"

## Modes

| Say | |
|---|---|
| "Private mode" / "Speak on the speakers" | answers only in your headphones (Bluetooth or wired), or on the screen if none |
| "Night mode" / "Day mode" | quieter voice, lights off (`luci.conf`), screens dimmed |
| "Quiet mode" / "Normal mode" | |
| "Retry", "Wrong", "Repeat" | listen again, try another meaning, repeat the last answer |
| "Shut up", "Never mind" | |

## Maths, facts and fun

"What's 15 percent of 80?", "Convert 10 miles to kilometres", "Random number between 1 and 50", "Roll a dice", "Flip a coin", "Should I play or sleep?", "Magic 8 ball", "Tell me a joke / a fact / a story / a quote", "Capital of Peru", "Which country has Lima as capital?", "Currency of Japan", "Start the capital quiz", "Rate my setup", "Roast me", "Compliment me", and the usual small talk: "Who are you?", "How old are you?", "Do you sleep?", "What's your favourite game?"…

## Robot vacuum (optional)

With a Narwal robot set up in the config, start with "robot": "Robot, clean the house", "Robot, vacuum only", "Robot, mop", "Robot, pause / resume", "Robot, go home", "Robot, where are you?", "Robot battery", "Robot status".
