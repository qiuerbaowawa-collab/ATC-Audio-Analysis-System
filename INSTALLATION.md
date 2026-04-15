# Installation & Setup Guide

## 📋 Requirements

- Modern web browser (Chrome 90+, Firefox 88+, Safari 14+, Edge 90+)
- No server required
- No installation needed
- Works completely offline

## 🚀 Installation Methods

### Method 1: Direct File Usage (Easiest)

#### Windows/Mac/Linux

```bash
# 1. Download the file
# Click "index_professional.html" from the repository

# 2. Open the file
# Double-click index_professional.html

# OR open in browser address bar:
# file:///path/to/index_professional.html
```

✅ **Pros:**
- Instant use, no setup
- Completely offline
- No dependencies

❌ **Cons:**
- Can't access via URL

### Method 2: Local Server (Recommended for Sharing)

#### Python 3 (Windows/Mac/Linux)

```bash
# Navigate to the directory
cd path/to/ATC-Audio-Analysis-System

# Start server
python -m http.server 8000

# Open browser to:
http://localhost:8000
```

#### Python 2 (Older versions)

```bash
python -m SimpleHTTPServer 8000
```

#### Node.js

```bash
# Install http-server if not already installed
npm install -g http-server

# Start server
http-server

# Open browser to:
http://localhost:8080
```

#### Using npm (if package.json exists)

```bash
npm install
npm start
```

✅ **Pros:**
- Can share via local network
- Better development environment
- Can be deployed easily

### Method 3: Online Deployment

#### Netlify (Recommended - Free & Easy)

```bash
# 1. Visit https://www.netlify.com
# 2. Sign up with GitHub account
# 3. Choose "New site from Git"
# 4. Select this repository
# 5. Click "Deploy site"
# 6. Get public URL automatically
```

#### GitHub Pages

```bash
# 1. Create a GitHub repository
# 2. Push this code to main or master branch
# 3. Go to Settings > Pages
# 4. Select main/master as source
# 5. Get URL: https://username.github.io/repo-name
```

#### Vercel

```bash
# 1. Visit https://vercel.com
# 2. Connect your GitHub account
# 3. Import this repository
# 4. One-click deployment
# 5. Get URL automatically
```

#### Traditional Web Server

```bash
# 1. Upload files to your web server
# 2. Ensure index_professional.html is accessible
# 3. Access via: https://yourdomain.com
```

✅ **Pros:**
- Public access
- Professional appearance
- Can share easily

## 📦 Docker (Optional)

### Build Docker Image

```dockerfile
# Dockerfile
FROM nginx:alpine

COPY . /usr/share/nginx/html

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
```

### Run

```bash
# Build
docker build -t atc-analysis .

# Run
docker run -p 80:80 atc-analysis

# Access
http://localhost
```

## ✅ Verification

After setup, verify the system works:

1. **Open the application**
   - See landing page with "Upload File" section

2. **Upload a test file**
   - Try uploading a text file with ATC communications

3. **Run analysis**
   - Click "🚀 Start Analysis"
   - Should show results in 5-10 seconds

4. **Check features**
   - View different tabs (recognized, extracted, stats)
   - Try exporting in different formats

## 🔧 Troubleshooting

### Issue: Browser Shows Blank Page

**Solution:**
- Check browser console (F12) for errors
- Try different browser
- Clear cache and reload (Ctrl+Shift+R or Cmd+Shift+R)
- Use a modern browser (Chrome, Firefox, Safari, Edge)

### Issue: File Upload Not Working

**Solution:**
- Check file format is supported (ZIP, TXT, MP3, WAV)
- File should not be too large (test with < 10MB first)
- Try different file
- Check browser file upload permissions

### Issue: Cannot Import JSZip Library

**Solution:**
- Check internet connection (needed to load JSZip from CDN)
- Try downloading JSZip manually and placing in project
- Use alternative: extract ZIP manually first, then upload TXT

### Issue: Slow Processing

**Solution:**
- Close other browser tabs
- Try smaller file first
- Use modern browser
- Check system RAM availability

## 📚 Next Steps

After successful installation:

1. **Read documentation**
   - [User Guide](./docs/USER_GUIDE.md)
   - [Quick Start](./docs/QUICK_START.txt)
   - [Features](./docs/FEATURES.md)

2. **Try with sample data**
   - Use provided example ATC communications
   - Test all features

3. **Customize (optional)**
   - Modify colors in CSS
   - Add more ATC patterns
   - Extend language support

## 💡 Tips

- **For Development:** Use Method 2 (Local Server)
- **For Sharing:** Use Method 3 (Online Deployment)
- **For Quick Testing:** Use Method 1 (Direct File)

## 🆘 Getting Help

- Check [README.md](../README.md)
- Review [User Guide](./USER_GUIDE.md)
- Open an [GitHub Issue](../../issues)
- Join [Discussions](../../discussions)
- Email: support@atc-analysis.com

---

**You're all set!** Start analyzing ATC communications. ✈️
