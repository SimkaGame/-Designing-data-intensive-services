
$client = New-Object System.Net.Http.HttpClient
$client.Timeout = [TimeSpan]::FromSeconds(15)

$tasks = @(
    for ($i = 1; $i -le 100; $i++) {
        $client.GetAsync("http://localhost:8080/api/catalog/products")
    }
)

try {
    $responses = [System.Threading.Tasks.Task]::WhenAll($tasks).GetAwaiter().GetResult()

    $results = $responses | ForEach-Object {
        [int]$_.StatusCode
    }

    $results | Group-Object | Select-Object Name, Count
}
finally {
    $client.Dispose()
}