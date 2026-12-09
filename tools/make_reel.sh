#!/bin/bash
# usage: make_reel.sh prefix output.mp4   (expects prefix_0..4.png)
P=$1; O=$2; F=0.5
Z="scale=1080:1920,zoompan=z='min(zoom+0.0006,1.04)':d=135:s=1080x1920:fps=30,format=yuv420p"
ffmpeg -y -loglevel error $(for i in 0 1 2 3 4; do echo -i ${P}_$i.png; done) -i ${P}_music.wav \
 -filter_complex "[0]$Z[v0];[1]$Z[v1];[2]$Z[v2];[3]$Z[v3];[4]$Z[v4];[v0][v1]xfade=transition=slideleft:duration=$F:offset=4[a];[a][v2]xfade=transition=slideleft:duration=$F:offset=8[b];[b][v3]xfade=transition=slideleft:duration=$F:offset=12[c];[c][v4]xfade=transition=fade:duration=$F:offset=16[v];[5:a]loudnorm=I=-14:TP=-1.5:LRA=11[au]" \
 -map "[v]" -map "[au]" -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -c:a aac -shortest -movflags +faststart $O
