from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

app = FastAPI(title="CareerConnect Phase 1 Test Application")


@app.get("/test-form", response_class=HTMLResponse)
async def test_form(request: Request):
    return """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Local Job Application Test</title></head>
<body>
  <main>
    <h1>Local Job Application Test Form</h1>
    <form id="application-form" method="get">
      <label for="full-name">Full name</label>
      <input id="full-name" name="full_name" required>

      <label for="email">Email</label>
      <input id="email" name="email" type="email" required>

      <label for="phone">Phone</label>
      <input id="phone" name="phone" required>

      <label for="location">Location</label>
      <input id="location" name="location" required>

      <label for="resume">Resume PDF</label>
      <input id="resume" name="resume" type="file" accept="application/pdf" required>

      <button id="submit-button" type="submit">Submit application</button>
    </form>
    <section id="confirmation" hidden>
      <h2>Application submitted</h2>
      <p>Confirmation ID: <strong id="confirmation-id">CC-TEST-0001</strong></p>
    </section>
  </main>
  <script>
    document.getElementById('application-form').addEventListener('submit', (event) => {
      event.preventDefault();
      document.getElementById('application-form').hidden = true;
      document.getElementById('confirmation').hidden = false;
    });
  </script>
</body>
</html>
"""
