# Path to Oh My Fish install.
set -q XDG_DATA_HOME
  and set -gx OMF_PATH "$XDG_DATA_HOME/omf"
  or set -gx OMF_PATH "$HOME/.local/share/omf"

# Customize Oh My Fish configuration path.
#set -gx OMF_CONFIG "/home/raphael/.config/omf"

# Load oh-my-fish configuration.
source $OMF_PATH/init.fish

# Google Cloud SDK
source $HOME/google-cloud-sdk/path.fish.inc

set fish_greeting ""

# emacs ansi-term support
if test -n "$EMACS"
  function fish_title
    true
  end
  set -x TERM eterm-color
end

# rbenv setup
set -gx PATH $HOME/.rbenv/bin $PATH
set -gx PATH $HOME/.rbenv/shims $PATH
rbenv rehash >/dev/null ^&1

# bobthefish setup
set -g theme_color_scheme gruvbox

alias e=emacs
alias vi=nvim
alias vim=nvim
alias pbcopy='xclip -selection clipboard'
alias pbpaste='xclip -selection clipboard -o'
alias dots='git --git-dir=$HOME/.dots.git/ --work-tree=$HOME'

set -gx GOPATH /home/raphael/go
set -gx PATH $PATH $GOPATH/bin $HOME/scripts
set -gx PATH $PATH $HOME/.gem/ruby/2.4.0/bin
set -gx EDITOR nvim

function cdg
    cd (gcd $argv)
end
