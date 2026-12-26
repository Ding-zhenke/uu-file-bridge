# Leave all history in place. Only completed bridge jobs are safe to reuse.
function Confirm-BridgeQueue($grid) {
 $count=$grid.Current.RowCount
 for($i=0;$i -lt $count;$i++){
  $file=$grid.GetItem($i,0).Current.Name
  if($file -cnotmatch '^uuf-([0-9a-f]{32})\.zip$' -or $grid.GetItem($i,1).Current.Name -cne '4'){return $false}
  $id=$Matches[1]
  $src=$grid.GetItem($i,3).Current.Name
  $dst=$grid.GetItem($i,4).Current.Name
  if(!$src.EndsWith(('\uuf-out-'+$id+'\'+$file),[StringComparison]::Ordinal) -or
     !$dst.TrimEnd('\').EndsWith(('\uuf-in-'+$id),[StringComparison]::Ordinal)){return $false}
 }
 return $grid.Current.RowCount -eq $count
}
