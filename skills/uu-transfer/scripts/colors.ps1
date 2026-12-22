function Read-Indicator($e,$width=500){
 $r=$e.Current.BoundingRectangle
 $area=$a.Current.BoundingRectangle
 $b=[Drawing.Bitmap]::new([int]$area.Width,[int]$area.Height)
 $g=[Drawing.Graphics]::FromImage($b)
 $p=[Quiet+Point]::new()
 $p.X=[int]$r.X;$p.Y=[int]$r.Y
 [void][Quiet]::ScreenToClient($h,[ref]$p)
 try{
  $dc=$g.GetHdc()
  try{$ok=[Quiet]::PrintWindow($h,$dc,3)}finally{$g.ReleaseHdc($dc)}
  if(!$ok){throw 'No panel render'}
  $count=0;$light=0
  for($y=0;$y -lt $r.Height;$y+=2){for($x=0;$x -lt [Math]::Min([double]$width,$r.Width);$x+=2){
    $color=$b.GetPixel($p.X+$x,$p.Y+$y)
    if($color.B-$color.R -gt 70 -or $color.G-$color.R -gt 70){$count++}
    if($color.B -gt 110){$light++}
  }}
  if(!$light){throw 'No usable panel rendering'}
  return $count
 }finally{$g.Dispose();$b.Dispose()}
}
