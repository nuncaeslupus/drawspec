# The README demo: `make demo` renders this to demo/demo.gif.
Output demo/demo.gif
Require drawspec
Set Shell bash
Set FontSize 15
Set Width 1240
Set Height 760
Set Padding 20
Set Theme "Catppuccin Mocha"
Set TypingSpeed 45ms

Hide
Type "cd demo && export PS1='$ ' && clear"
Enter
Show

Type "# A model wrote a diagram with a coordinate and a typo:"
Enter
Type "drawspec validate broken.json"
Sleep 400ms
Enter
Sleep 3.5s

Type "# Every mistake names its field. Fixed, it renders:"
Enter
Type "drawspec render nightly.json --format text"
Sleep 400ms
Enter
Sleep 7s

Type "clear; drawspec render nightly.json -o nightly.svg && ls -l nightly.svg"
Sleep 400ms
Enter
Sleep 4s
