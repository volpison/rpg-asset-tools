# Loop editor (BGM and BGS)

Music in RPG Maker MZ is Ogg Vorbis (`.ogg`). A file can carry two tags, **LOOPSTART** and
**LOOPLENGTH**. When both are in the file, the game repeats that part of the song instead of the whole
file. Both numbers are counted in **samples** of the file itself (at 44100 Hz, 3 seconds is sample 132300;
other files may use 48000 Hz or 22050 Hz, and the editor reads the real rate). The loop ends at
LOOPSTART + LOOPLENGTH and then jumps back to LOOPSTART.

The loop editor shows these numbers on the waveform, lets you listen to them, change them and write them
back into the file. **Nothing is written until you press *Save tags...*.**

**Open it:** select one BGM or BGS row, then press *Loop editor...* in the details panel, or right-click
the row. For a quick listen with no editing, *Open in external player...* (also in the details panel, the
right-click menu and on a double-click) plays any sound, ME and SE too, with your system's default player. (ME and SE play once, so they have no loop
editor.) The loop editor opens only `.ogg` files; an `.m4a` file or an Ogg Opus file gets an explanation instead.

**One-time setup:** the loop editor needs two small extra packages, which the rest of the app does not:

```
python -m pip install numpy soundfile
```

(the same two packages are listed in `rpg_asset_tools/requirements-audio.txt`). Without them the button
explains what to install.

**What you see**

* The waveform, with a time ruler. **Mouse wheel** zooms, **Shift + wheel** or the scroll bar moves, a **click**
  moves the cursor. Zoom in far enough and you see single samples.
* An orange bar above the wave from the loop start to the loop end, labelled with LOOPSTART and LOOPLENGTH.
  A grey bar means the file has no loop tags, so the whole file repeats.
* Below the wave: LOOPSTART and LOOPLENGTH exactly as stored in the file, where the loop plays from and to,
  the file length, the cursor and the sample under the mouse, each in samples and as minutes:seconds.
* Remarks in plain words when something looks unusual (tag names in lower case, a value that is not a whole
  number, a loop that ends after the end of the file, LOOPSTART without LOOPLENGTH, and so on).

**The window's boxes**

The controls are grouped: *Play* (Play, Stop, From loop start, Hear the seam, Loop like the game; below them Volume, Pitch, Pan and
*Reset pitch/pan*), *View*
(zoom buttons and Seam view), *Loop points* (the three number boxes, Start/End = cursor, Snap to zero crossing)
and *Tools* (Suggest loops..., BPM finder..., the beat grid and metronome, loop length in bars). **Revert** and **Save tags...**
are at the lower right, next to the hint line.

**Pitch and pan.** *Pitch* (50-150, 100 = normal) and *Pan* (-100 left to 100 right) behave like the game's
*Play BGM* settings: pitch changes the speed and the tone together, so 150 is faster and higher. They are only
for listening to how the song will sound in the game; they are never written to the file, and the loop points,
beat grid and metronome are unaffected. Pan is available for stereo files only. *Reset pitch/pan* puts both back.

**Listening**

* *Play / Pause* plays from the cursor. *Stop* returns the cursor to where playing started.
* *Loop like the game* (on by default) jumps from the loop end back to the loop start, exactly on the sample.
  Turn it off to play the file once.
* *From loop start* starts at the loop start. *Hear the seam* starts 3 seconds before the loop end so you
  hear the jump itself: a click or a rhythm slip at the jump means the loop points are not right.

**Changing the loop**

* **Drag** the orange markers at the two ends of the loop bar. With *Snap to zero crossing* on (the default),
  a marker moves to the nearest place within 20 ms where the sound crosses zero going up; jumping between two
  such places does not click.
* Or **type** the numbers in *Loop start*, *Length* or *Loop end*: samples (`132300`), seconds (`3 s` or
  `3.5`) or minutes:seconds (`1:23.5`). Typed values are used exactly (no snapping). Changing *Loop start*
  keeps the loop end where it is; changing *Length* moves the end.
* *Start = cursor* / *End = cursor* put a marker where the cursor is (click the wave to place it). For a
  file without a loop, the first marker you set creates one.
* While you edit, *Play*, *From loop start* and *Hear the seam* use the new loop, so you can hear it before
  saving. *Revert* goes back to what the file holds.
* **Save tags...** shows the old and the new tags and asks. Then it copies the file to
  `.asset_tools/backups/`, writes the new tags, checks the result (same sound, same headers, and the values
  RPG Maker's own reader finds) and only then replaces the file. **Undo** in the main window puts the old
  file back (it refuses if the file was changed after saving). The sound itself is never changed, only the
  comment header. Close RPG Maker MZ and the game first so the file is not in use.
* Both tags are written in upper case, and LOOPSTART and LOOPLENGTH are placed so the game reads them
  correctly. If a file has a comment block too big for the game (a picture or a long text inside), it is
  refused with an explanation instead of being changed: nothing would be readable by the game.
* Closing the window with unsaved changes asks whether to save them.

**BPM finder**

*BPM finder...* (in the *Tools* box) helps when you do not know the tempo. It has two parts, and both end in the
beat grid of the window (nothing is written to the audio file).

* **Detect** listens to the song and lists the most likely tempi, best first, with a *Sure* percentage and a guess
  of the first beat of a bar. Tick *Only the loop part* to listen only between the loop markers (for a song whose
  intro has another tempo). **Use tempo and first beat** sets both; **Use tempo only** keeps your first beat.
  The method can resolve about 0.01 BPM and was checked on generated click tracks (within 0.05 BPM); how close
  it gets on real songs has not been measured, so always check it. Computers also confuse a tempo with its half
  or double, so the list offers those: use a row, turn on the metronome (it needs a beat grid, so use a row
  first) and, if it feels wrong, use another row. Which beat is "beat 1" is only a
  guess: if the bar lines are on the wrong beat, put the cursor on the right one and press *First beat = cursor*.
  The guess uses the *beats per bar* box as it is when you press Detect; if you change it afterwards, the
  listed first beats no longer fit and only **Use tempo only** stays available until you detect again.
  Ambient music, very short songs and songs whose tempo changes cannot be measured; then tap it or type it.
* **Tap** the button in time with the music (click, or the space bar while the button has the focus). Three taps
  show a tempo and more taps make it steadier; a pause of two seconds starts again. If the song is playing at
  a Pitch other than 100, tap what you hear: the result is converted to the song's own tempo. **Use tapped tempo** sets the BPM
  and keeps your first beat.

**Beat grid, metronome and loops in bars**

Many songs are made at a fixed tempo, and a good loop is a whole number of bars. The second row of the editor
helps with that:

* Type the **BPM** and the **First beat** (where beat 1 of a bar falls: samples, seconds or minutes:seconds,
  or press *First beat = cursor* after clicking the wave on a downbeat). Set *beats per bar* (4 by default).
  The **Beat grid** is drawn over the wave: thin lines for beats, strong numbered lines for bars. Zoom in on
  the start of the song to place the first beat exactly. The grid runs backwards from the first beat too.
* The grid is remembered **for each song** in `.asset_tools/loop_grids.json` in your project (never in the
  audio file, so RPG Maker does not see it). It is tied to the file's path, so renaming the song forgets it.
  Clear the BPM box to remove a grid.
* **Snap to beat / Snap to bar** moves a dragged marker (or *Start/End = cursor*) to the nearest beat or bar
  line. While it is on it replaces the zero-crossing snap.
* **Loop length in bars** + *Set loop length* keeps the loop start and sets the end that many bars later
  (use a start on a bar line). *BPM from loop* does the opposite: if you know the loop is, say, 8 bars long, it
  works out the BPM from the loop length and puts the first beat at the loop start.
* **Metronome** adds a click on every beat (higher and louder on the first beat of a bar). It is mixed into
  the sound itself, so it stays exactly in time with the music and with the loop jump. It only plays in the
  editor; it is not written to the file. A song with a changing tempo needs a different approach (one fixed
  tempo per song for now).

**Seam view**

Some loops are best found by hand, by looking at the join. Turn on **Seam view** (in the *View* box, with the zoom buttons)
and what lies to the right of the loop end changes (the view itself stays where it is, so you can switch the option on and off to compare the same place): instead of the rest of the file (the
real outro), it shows **what the game plays after the jump, the beginning of the loop** from the loop start
on. That part is drawn in orange and labelled "after the jump". The two waves meet at the dashed white line, so
you can see whether the shape, the level and the beat carry on across the join, and, zoomed in, whether the
two sides meet at the same height. *Zoom to seam* zooms to the loop end. (One exception: if the loop ends at
the very end of the file, the view scrolls just enough to show the part after the jump.)

* The beat grid and the time ruler follow: to the right of the jump they show the positions of the loop's
  beginning (the numbers there are the file's own times, so they start again from the loop start).
* Clicking in the orange part places the cursor at the matching sample of the loop's beginning (the sample
  you would hear), and the cursor shows a dashed twin on the other side of the jump.
* While Seam view is on, the view does **not** follow the playing cursor: it stays on the jump, and the cursor
  crosses it on every pass (after the jump it shows a dashed twin in the orange part). Turn Seam view off to
  follow the cursor again.
* Drag the loop markers as usual and the picture follows. The view shows at most 15 seconds after the jump.
* It only changes how the wave is drawn. Nothing is written to the file and playing is not affected.

**Suggest loops**

*Suggest loops...* (in the *Tools* box) compares the song with itself to find places where the music
repeats, so that the jump from the loop end back to the loop start is hard to hear. It does not need a BPM,
but it works best on music with a clear beat or a repeating pattern.

* Choose *Find start and end*, or keep the current start (or end) and look for the other point only (within a
  quarter of a second of where it is now), and set the *Shortest loop*. Press *Search*; it runs in the
  background and takes a few seconds for a long song. A song longer than about 6 minutes is compared in a
  coarser way to save memory (the window says so); the points are still refined to the exact sample, but
  the search may miss a very short repeat.
* The table lists up to 8 suggestions, best first, with the start, the end, the length (also in bars when the
  song has a beat grid) and a *Match* percentage: how alike the music, and the waveform right at the jump, are.
* **Use** puts the chosen points in the editor (nothing is saved until *Save tags...*; *Revert* undoes it).
  **Use and hear the seam** (or a double-click) also plays the jump. Always listen: it is a suggestion, not
  a promise. Songs without a repeating part give no suggestions.

**Good to know:** the editor shows the loop the way the game reads it. RPG Maker MZ (checked against
`js/rmmz_core.js` of version 1.0.0) does not read tags like a standard Vorbis tool does:

* Tag names must be in **upper case**; `loopstart` is not found.
* **LOOPSTART alone is ignored** and the whole file repeats. LOOPLENGTH alone starts the loop at sample 0.
* A loop needs a LOOPLENGTH above 0.
* A comment block long enough to run onto a second Ogg page (for example a big cover picture or long
  description stored before the loop tags) hides the tags from the game.
* If a tag is followed by a comment 48 to 57 bytes long, the game can add a digit to the number.

When the game would read something different from what the file says, a remark under the waveform says so.
