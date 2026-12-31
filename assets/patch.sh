#!/bin/sh
# @TITLE@ - unofficial NTSC patch, for macOS and Linux (needs perl, which is normally there)
#   sh patch.sh ORIGINAL...      writes the fixed file next to the original. The original is not changed.
cd_here=$(cd "$(dirname "$0")" && pwd) || exit 1
[ $# -gt 0 ] || { echo "Usage: sh patch.sh ORIGINAL..."; echo "Give it: @INPUTS@"; exit 1; }
command -v perl >/dev/null || { echo "perl is not installed. Use patch.html in a browser instead."; exit 1; }
HERE="$cd_here" exec perl - "$@" <<'PERL'
use strict; use warnings; use Digest::SHA qw(sha1_hex); use File::Basename; use Fcntl;
my @T = (
@TABLE@);
my $bad = 0;
sub slurp { open(my $f, '<:raw', $_[0]) or return undef; local $/; my $d = <$f>; $d = '' unless defined $d; return $d }
sub bps { my ($s, $p) = @_; my $i = 4; my $o = '';
  my $num = sub { my ($d, $m) = (0, 1); while (1) { my $x = ord(substr($p, $i++, 1)); $d += ($x & 127) * $m; return $d if $x & 128; $m *= 128; $d += $m } };
  my $size = $num->(); $num->(); my $meta = $num->(); $i += $meta; my ($a, $b) = (0, 0);
  my $rel = sub { my $n = $num->(); ($n & 1) ? -($n >> 1) : ($n >> 1) };
  while ($i < length($p) - 12) { my $n = $num->(); my $l = ($n >> 2) + 1; my $c = $n & 3;
    if ($c == 0) { $o .= substr($s, length($o), $l) } elsif ($c == 1) { $o .= substr($p, $i, $l); $i += $l }
    elsif ($c == 2) { $a += $rel->(); $o .= substr($s, $a, $l); $a += $l }
    else { $b += $rel->(); $o .= substr($o, $b++, 1) for 1 .. $l } }
  return $o }
for my $in (@ARGV) {
  my $s = slurp($in); if (!defined $s) { print "$in: cannot read it\n"; $bad = 1; next }
  my $h = sha1_hex($s); my ($e) = grep { $_->[0] eq $h } @T;
  if (grep { $_->[1] eq $h } @T) { print "$in: this is already the fixed version\n"; next }
  if (!$e) { print "$in: NOT the right original, nothing written\n  its SHA-1:  $h\n", map({ "  expected:   $_->[0]  ($_->[3])\n" } @T); $bad = 1; next }
  my $p = slurp("$ENV{HERE}/$e->[4]"); if (!defined $p) { print "missing patch file: $e->[4]\n"; $bad = 1; next }
  my $o = bps($s, $p); if (sha1_hex($o) ne $e->[1]) { print "$in: the result failed its check, nothing written\n"; $bad = 1; next }
  my $out = dirname($in) . "/$e->[2]";
  if (!sysopen(my $f, $out, O_WRONLY | O_CREAT | O_EXCL)) { print "cannot write $out ($!): nothing changed\n"; $bad = 1; next }
  else { binmode $f; print $f $o; close($f) or do { print "error while writing $out: $!\n"; $bad = 1; next } }
  print "OK: $out\n";
}
exit $bad;
PERL
