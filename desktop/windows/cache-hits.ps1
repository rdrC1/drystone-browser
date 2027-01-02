# Fails unless nearly every file of the sample came out of the compiler cache.
$stats = @{}
ccache --print-stats | ForEach-Object { $name, $value = $_ -split "`t"; $stats[$name] = [int64]$value }
$hits = $stats["direct_cache_hit"] + $stats["preprocessed_cache_hit"]
$all = $hits + $stats["cache_miss"]
ccache --show-stats --verbose
Write-Host "$hits of $all files came from the cache."
if ($all -lt 40 -or $hits -lt 0.9 * $all) {
    throw "The compiler cache does not work between machines: starting 16 of them would be wasted."
}
