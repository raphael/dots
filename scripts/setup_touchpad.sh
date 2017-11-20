#!/bin/bash

out=`xinput | grep Touchpad`
if [[ $out =~ "Atmel maXTouch Touchpad.+id=([0-9]+)" ]]
then
        id="${BASH_REMATCH[1]}"
else
    echo "ID: $out doesn't match"
    exit 1
fi
echo "ID: $id"

out=`xinput list-props $id | grep Tapping Enabled`
if [[ $out =~ "Tapping Enabled \\(([0-9]+)\\):" ]]
then
        sid="${BASH_REMATCH[1]}"
else
    echo "Tapping: $out doesn't match"
    exit 1
fi
xinput set-prop $id $sid 1

out=`xinput list-props $id | grep Tapping Drag Lock`
if [[ $out =~ "Tapping Drag Lock Enabled \\(([0-9]+)\\):" ]]
then
        sid="${BASH_REMATCH[1]}"
else
    echo "Tapping Drag Lock: $out doesn't match"
    exit 1
fi
xinput set-prop $id $sid 1

out=`xinput list-props $id | grep Natural Scrolling Enabled`
if [[ $out =~ "Natural Scrolling Enabled \\(([0-9]+)\\):" ]]
then
        sid="${BASH_REMATCH[1]}"
else
    echo "Natural Scrolling Enabled: $out doesn't match"
    exit 1
fi
xinput set-prop $id $sid 1

out=`xinput list-props $id | grep Accel Speed`
if [[ $out =~ "Accel Speed \\(([0-9]+)\\):" ]]
then
        sid="${BASH_REMATCH[1]}"
else
    echo "Accel Speed: $out doesn't match"
    exit 1
fi
xinput set-prop $id $sid 0.7

