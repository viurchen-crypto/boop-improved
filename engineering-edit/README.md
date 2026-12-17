# History of Engineering — beat-synced edit

Procedurally rendered 1080x1920 motion-graphics edit (16 bars, ~30 s at 128 BPM).

    ./fetch_fonts.sh                 # once
    ./build.sh                       # built-in original synthesized score
    ./build.sh audio/track.mp3 12.5  # your own audio, starting at 12.5 s
    EDIT_BPM=130 ./build.sh ...      # match your track's tempo (110-154 keeps it 25-35 s)

Audio files are not included or downloaded by this project; supply your own.
