#!/bin/bash -ex

DIR=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )

echo Setting up configs

# SSH (first to fail fast if /mnt is not mounted)
mkdir -p $HOME/.ssh
cp /mnt/src/id_rsa $HOME/.ssh
cp /mnt/src/id_rsa.pub $HOME/.ssh

# docker
sudo systemctl enable docker.service
sudo cp $DIR/etc/systemd/system/docker.service /etc/systemd/system/docker.service

# Enable italics in tmux
tic $DIR/xterm-256color-italic.terminfo

# Screen hotplug setup
sudo cp $DIR/etc/systemd/system/hotplug.service /etc/systemd/system/hotplug.service
sudo cp $DIR/etc/udev/rules.d/95-monitor-hotplug.rules /etc/udev/rules.d
sudo udevadm control --reload-rules
