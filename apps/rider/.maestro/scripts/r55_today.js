// R55 (Maestro runScript on the host): today's date in India (the chart's bar id: bar-YYYY-MM-DD), for r42-earnings.
var now = new Date(Date.now() + 330 * 60000);
output.today = now.toISOString().slice(0, 10);
