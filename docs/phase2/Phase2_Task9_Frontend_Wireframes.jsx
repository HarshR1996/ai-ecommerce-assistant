import { useState } from "react";

const screens = [
  {
    id: "home",
    title: "AI Dashboard",
    subtitle: "Main screen — entry point for all AI features",
    apiNote: "GET /usage/{user_id} on load",
  },
  {
    id: "listing",
    title: "Generate Listing",
    subtitle: "Upload template + product input → get filled Excel",
    apiNote: "POST /listing/generate → poll /status → GET /download",
  },
  {
    id: "listing-preview",
    title: "Listing Preview",
    subtitle: "Review AI-filled data before downloading",
    apiNote: "Data from /listing/status (COMPLETED) response",
  },
  {
    id: "images",
    title: "Generate Images",
    subtitle: "Upload reference photos → get AI product images",
    apiNote: "POST /images/generate → poll /status → GET /download",
  },
  {
    id: "image-preview",
    title: "Image Preview",
    subtitle: "Review generated images, regenerate if needed",
    apiNote: "Data from /images/status (COMPLETED) response",
  },
  {
    id: "combined",
    title: "Complete Product Setup",
    subtitle: "Template + photos in one flow → listing + images",
    apiNote: "POST /listing/generate + POST /images/generate (parallel)",
  },
];

function AIDashboard() {
  return (
    <div className="flex flex-col h-full bg-white rounded-lg border border-gray-200 overflow-hidden">
      <div className="px-5 py-4 border-b border-gray-100 bg-gray-50">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">AI Assistant</h2>
            <p className="text-sm text-gray-500">Automate your Meesho listings</p>
          </div>
          <div className="text-right">
            <p className="text-xs text-gray-400">This month</p>
            <p className="text-sm font-medium text-gray-700">42 / 500 listings</p>
          </div>
        </div>
      </div>
      <div className="flex-1 p-5">
        <div className="grid grid-cols-3 gap-4 mb-6">
          {[
            { label: "Listings Used", value: "42 / 500", pct: 8 },
            { label: "Images Used", value: "156 / 1,000", pct: 16 },
            { label: "Cost This Month", value: "₹2,072", sub: "Standard plan" },
          ].map((s, i) => (
            <div key={i} className="p-4 rounded-lg bg-gray-50 border border-gray-100">
              <p className="text-xs text-gray-400 mb-1">{s.label}</p>
              <p className="text-lg font-semibold text-gray-900">{s.value}</p>
              {s.pct !== undefined && (
                <div className="mt-2 h-1.5 bg-gray-200 rounded-full">
                  <div className="h-full bg-blue-500 rounded-full" style={{ width: `${s.pct}%` }} />
                </div>
              )}
              {s.sub && <p className="text-xs text-gray-400 mt-1">{s.sub}</p>}
            </div>
          ))}
        </div>
        <div className="grid grid-cols-3 gap-4">
          {[
            { icon: "📄", title: "Generate Listing", desc: "Fill Meesho template with AI", color: "bg-emerald-50 border-emerald-200 hover:border-emerald-400" },
            { icon: "📸", title: "Generate Images", desc: "Create professional product photos", color: "bg-violet-50 border-violet-200 hover:border-violet-400" },
            { icon: "🚀", title: "Complete Setup", desc: "Listing + images in one go", color: "bg-amber-50 border-amber-200 hover:border-amber-400" },
          ].map((c, i) => (
            <button key={i} className={`p-5 rounded-lg border-2 text-left transition-all ${c.color}`}>
              <span className="text-2xl">{c.icon}</span>
              <h3 className="mt-2 font-semibold text-gray-900">{c.title}</h3>
              <p className="text-sm text-gray-500 mt-1">{c.desc}</p>
            </button>
          ))}
        </div>
        <div className="mt-6">
          <h3 className="text-sm font-medium text-gray-700 mb-3">Recent tasks</h3>
          <div className="space-y-2">
            {[
              { type: "Listing", products: "10 watches", status: "Completed", time: "2 min ago", color: "text-emerald-600 bg-emerald-50" },
              { type: "Images", products: "4 images", status: "Processing...", time: "Just now", color: "text-blue-600 bg-blue-50" },
              { type: "Combined", products: "25 kurtis", status: "Completed", time: "1 hour ago", color: "text-emerald-600 bg-emerald-50" },
            ].map((t, i) => (
              <div key={i} className="flex items-center justify-between p-3 rounded-lg bg-gray-50 border border-gray-100">
                <div className="flex items-center gap-3">
                  <span className={`text-xs font-medium px-2 py-0.5 rounded ${t.color}`}>{t.type}</span>
                  <span className="text-sm text-gray-700">{t.products}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-sm text-gray-500">{t.status}</span>
                  <span className="text-xs text-gray-400">{t.time}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function GenerateListing() {
  const [step, setStep] = useState(1);
  return (
    <div className="flex flex-col h-full bg-white rounded-lg border border-gray-200 overflow-hidden">
      <div className="px-5 py-4 border-b border-gray-100 bg-gray-50">
        <h2 className="text-lg font-semibold text-gray-900">Generate Listing</h2>
        <div className="flex gap-6 mt-3">
          {["Upload template", "Add products", "Processing", "Preview & download"].map((s, i) => (
            <div key={i} className="flex items-center gap-2">
              <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-medium ${i + 1 <= step ? "bg-emerald-500 text-white" : "bg-gray-200 text-gray-500"}`}>{i + 1}</div>
              <span className={`text-sm ${i + 1 <= step ? "text-gray-900 font-medium" : "text-gray-400"}`}>{s}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="flex-1 p-5 overflow-auto">
        {step === 1 && (
          <div>
            <div className="border-2 border-dashed border-gray-300 rounded-xl p-10 text-center hover:border-emerald-400 transition-colors cursor-pointer">
              <div className="text-4xl mb-3">📄</div>
              <p className="text-gray-700 font-medium">Drop your Meesho Excel template here</p>
              <p className="text-sm text-gray-400 mt-1">or click to browse (.xls, .xlsx, max 10 MB)</p>
              <p className="text-xs text-gray-400 mt-3">Must be original template downloaded from Meesho Seller Hub</p>
            </div>
            <button onClick={() => setStep(2)} className="mt-4 px-6 py-2.5 bg-emerald-500 text-white rounded-lg font-medium hover:bg-emerald-600 transition-colors">Next: Add Products →</button>
          </div>
        )}
        {step === 2 && (
          <div>
            <p className="text-sm text-gray-600 mb-2">Template detected: <span className="font-medium text-gray-900">Chronograph Watches</span> (67 columns, 305 rows available)</p>
            <div className="border-2 border-dashed border-violet-300 rounded-xl p-8 text-center hover:border-violet-400 transition-colors cursor-pointer mb-4">
              <div className="text-4xl mb-3">📸</div>
              <p className="text-gray-700 font-medium">Drop product photos here (2-4 per product)</p>
              <p className="text-sm text-gray-400 mt-1">JPG, PNG, or WebP • Max 10 MB each</p>
              <p className="text-xs text-gray-400 mt-2">Each group of 2-4 photos = one product row in template</p>
            </div>
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-1">Or add text descriptions (optional)</label>
              <textarea className="w-full h-20 border border-gray-300 rounded-lg p-3 text-sm text-gray-700 focus:outline-none focus:ring-2 focus:ring-emerald-200" placeholder="Blue dial chronograph watch, leather strap, analog display, water resistant..."></textarea>
            </div>
            <div className="flex items-center gap-6 p-4 bg-gray-50 rounded-lg border border-gray-100 mb-4">
              <div>
                <p className="text-sm font-medium text-gray-700">Products to generate</p>
                <p className="text-2xl font-semibold text-gray-900">10</p>
              </div>
              <div>
                <p className="text-sm font-medium text-gray-700">Estimated cost</p>
                <p className="text-2xl font-semibold text-gray-900">₹0.60</p>
              </div>
              <div>
                <p className="text-sm font-medium text-gray-700">Estimated time</p>
                <p className="text-2xl font-semibold text-gray-900">~20 sec</p>
              </div>
            </div>
            <button onClick={() => setStep(3)} className="px-6 py-2.5 bg-emerald-500 text-white rounded-lg font-medium hover:bg-emerald-600">Generate Listings →</button>
          </div>
        )}
        {step === 3 && (
          <div className="flex flex-col items-center justify-center py-16">
            <div className="w-16 h-16 border-4 border-emerald-200 border-t-emerald-500 rounded-full animate-spin mb-6"></div>
            <p className="text-lg font-medium text-gray-900">Generating listings...</p>
            <p className="text-sm text-gray-500 mt-2">7 / 10 products completed</p>
            <div className="w-64 h-2 bg-gray-200 rounded-full mt-4">
              <div className="h-full bg-emerald-500 rounded-full transition-all" style={{ width: "70%" }}></div>
            </div>
            <button onClick={() => setStep(4)} className="mt-8 text-sm text-gray-400 hover:text-gray-600">Skip to preview →</button>
          </div>
        )}
        {step === 4 && (
          <div>
            <div className="flex items-center gap-3 p-3 bg-emerald-50 border border-emerald-200 rounded-lg mb-4">
              <span className="text-emerald-600">✓</span>
              <span className="text-sm text-emerald-700 font-medium">10 products generated successfully • 28 columns filled per product • ₹0.60 total cost</span>
            </div>
            <div className="overflow-x-auto border border-gray-200 rounded-lg mb-4">
              <table className="w-full text-sm">
                <thead className="bg-gray-50">
                  <tr>
                    {["#", "Product Name", "Color", "Dial Shape", "Material", "HSN", "GST%"].map(h => (
                      <th key={h} className="px-3 py-2 text-left text-xs font-medium text-gray-500 border-b">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[
                    ["1", "Men Blue Dial Chronograph Watch — Stain...", "Blue", "Round", "Leather", "9102", "18%"],
                    ["2", "Men Black Analog Watch with Metal Stra...", "Black", "Round", "Stainless Steel", "9102", "18%"],
                    ["3", "Men Gold Chronograph Watch — Formal Occ...", "Gold", "Square", "Leather", "9102", "18%"],
                  ].map((r, i) => (
                    <tr key={i} className="border-b border-gray-100 hover:bg-gray-50">
                      {r.map((c, j) => (
                        <td key={j} className={`px-3 py-2 ${j === 0 ? "text-gray-400" : "text-gray-700"}`}>{c}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-gray-400 mb-4">Seller fields left blank: Meesho Price, MRP, SKU, Inventory, Image URLs — fill these before uploading to Meesho</p>
            <div className="flex gap-3">
              <button className="px-6 py-2.5 bg-emerald-500 text-white rounded-lg font-medium hover:bg-emerald-600">⬇ Download Filled Template</button>
              <button onClick={() => setStep(1)} className="px-6 py-2.5 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50">Generate Another</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function GenerateImages() {
  const [step, setStep] = useState(1);
  return (
    <div className="flex flex-col h-full bg-white rounded-lg border border-gray-200 overflow-hidden">
      <div className="px-5 py-4 border-b border-gray-100 bg-gray-50">
        <h2 className="text-lg font-semibold text-gray-900">Generate Images</h2>
        <div className="flex gap-6 mt-3">
          {["Upload photos", "Choose mode", "Processing", "Preview & download"].map((s, i) => (
            <div key={i} className="flex items-center gap-2">
              <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-medium ${i + 1 <= step ? "bg-violet-500 text-white" : "bg-gray-200 text-gray-500"}`}>{i + 1}</div>
              <span className={`text-sm ${i + 1 <= step ? "text-gray-900 font-medium" : "text-gray-400"}`}>{s}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="flex-1 p-5 overflow-auto">
        {step === 1 && (
          <div>
            <div className="border-2 border-dashed border-violet-300 rounded-xl p-10 text-center hover:border-violet-400 transition-colors cursor-pointer">
              <div className="text-4xl mb-3">📸</div>
              <p className="text-gray-700 font-medium">Drop 2-4 reference photos per product</p>
              <p className="text-sm text-gray-400 mt-1">Different angles for best results • JPG, PNG, WebP • Max 10 MB each</p>
            </div>
            <div className="mt-4 grid grid-cols-4 gap-3">
              {["Front view ✓", "Side view ✓", "Detail shot ✓", "Back view (optional)"].map((p, i) => (
                <div key={i} className={`p-3 rounded-lg border text-center text-sm ${i < 3 ? "bg-violet-50 border-violet-200 text-violet-700" : "bg-gray-50 border-gray-200 text-gray-400 border-dashed"}`}>{p}</div>
              ))}
            </div>
            <button onClick={() => setStep(2)} className="mt-4 px-6 py-2.5 bg-violet-500 text-white rounded-lg font-medium hover:bg-violet-600">Next: Choose Mode →</button>
          </div>
        )}
        {step === 2 && (
          <div>
            <p className="text-sm text-gray-600 mb-4">3 reference photos uploaded • Product detected: <span className="font-medium">Chronograph Watch</span></p>
            <div className="grid grid-cols-2 gap-4 mb-6">
              <button onClick={() => setStep(3)} className="p-5 rounded-lg border-2 border-violet-400 bg-violet-50 text-left">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xl">⚡</span>
                  <span className="font-semibold text-gray-900">Fast Mode</span>
                </div>
                <p className="text-sm text-gray-600">Images ready in ~48 seconds</p>
                <p className="text-sm text-gray-600">₹13.13 per product (4 AI images)</p>
                <p className="text-xs text-gray-400 mt-2">Best for: 1-3 products, quick edits</p>
              </button>
              <button onClick={() => setStep(3)} className="p-5 rounded-lg border-2 border-emerald-400 bg-emerald-50 text-left">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xl">💰</span>
                  <span className="font-semibold text-gray-900">Budget Mode</span>
                </div>
                <p className="text-sm text-gray-600">Images ready in 1-2 hours</p>
                <p className="text-sm text-gray-600">₹6.57 per product — 50% cheaper</p>
                <p className="text-xs text-gray-400 mt-2">Best for: 4+ products, bulk uploads</p>
              </button>
            </div>
            <div className="p-4 bg-gray-50 rounded-lg border border-gray-100">
              <p className="text-sm font-medium text-gray-700 mb-2">Images to generate</p>
              <div className="grid grid-cols-5 gap-2">
                {["Main (white bg)", "45° angle", "Dial close-up", "Infographic", "Lifestyle"].map((t, i) => (
                  <div key={i} className="p-2 rounded bg-white border border-gray-200 text-center">
                    <div className="w-full aspect-square bg-gray-100 rounded mb-1 flex items-center justify-center text-gray-300 text-xs">{i + 1}</div>
                    <p className="text-xs text-gray-600">{t}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
        {step === 3 && (
          <div className="flex flex-col items-center justify-center py-16">
            <div className="w-16 h-16 border-4 border-violet-200 border-t-violet-500 rounded-full animate-spin mb-6"></div>
            <p className="text-lg font-medium text-gray-900">Generating images...</p>
            <p className="text-sm text-gray-500 mt-2">Image 2 of 4 — Alternate angle</p>
            <div className="w-64 h-2 bg-gray-200 rounded-full mt-4">
              <div className="h-full bg-violet-500 rounded-full transition-all" style={{ width: "50%" }}></div>
            </div>
            <p className="text-xs text-gray-400 mt-3">Chained generation for maximum consistency</p>
            <button onClick={() => setStep(4)} className="mt-8 text-sm text-gray-400 hover:text-gray-600">Skip to preview →</button>
          </div>
        )}
        {step === 4 && (
          <div>
            <div className="flex items-center gap-3 p-3 bg-emerald-50 border border-emerald-200 rounded-lg mb-4">
              <span className="text-emerald-600">✓</span>
              <span className="text-sm text-emerald-700 font-medium">5 images generated • 4 AI + 1 infographic • All passed validation</span>
            </div>
            <div className="grid grid-cols-5 gap-3 mb-4">
              {[
                { type: "Main", status: "✓ Passed" },
                { type: "Angle", status: "✓ Passed" },
                { type: "Close-up", status: "✓ Passed" },
                { type: "Infographic", status: "✓ Passed" },
                { type: "Lifestyle", status: "⚠ Review", warn: true },
              ].map((img, i) => (
                <div key={i} className={`rounded-lg border overflow-hidden ${img.warn ? "border-amber-300" : "border-gray-200"}`}>
                  <div className="aspect-square bg-gray-100 flex items-center justify-center text-gray-300">1024×1024</div>
                  <div className="p-2">
                    <p className="text-xs font-medium text-gray-700">{img.type}</p>
                    <p className={`text-xs ${img.warn ? "text-amber-600" : "text-emerald-600"}`}>{img.status}</p>
                    <button className="text-xs text-violet-500 hover:text-violet-700 mt-1">Regenerate</button>
                  </div>
                </div>
              ))}
            </div>
            <div className="flex items-center gap-4 p-3 bg-gray-50 rounded-lg border border-gray-100 mb-4">
              <p className="text-sm text-gray-600">Compare with reference:</p>
              <div className="flex gap-2">
                {[1, 2, 3].map(i => (
                  <div key={i} className="w-12 h-12 bg-gray-200 rounded border border-gray-300 flex items-center justify-center text-xs text-gray-400">Ref {i}</div>
                ))}
              </div>
              <button className="ml-auto text-sm text-emerald-600 font-medium hover:text-emerald-700">✓ Images match my product</button>
            </div>
            <div className="flex gap-3">
              <button className="px-6 py-2.5 bg-violet-500 text-white rounded-lg font-medium hover:bg-violet-600">⬇ Download All Images</button>
              <button className="px-6 py-2.5 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50">⬇ Download ZIP</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

const screenComponents = {
  home: AIDashboard,
  listing: GenerateListing,
  "listing-preview": () => <GenerateListing />,
  images: GenerateImages,
  "image-preview": () => <GenerateImages />,
  combined: () => (
    <div className="flex flex-col h-full bg-white rounded-lg border border-gray-200 overflow-hidden">
      <div className="px-5 py-4 border-b border-gray-100 bg-gray-50">
        <h2 className="text-lg font-semibold text-gray-900">Complete Product Setup</h2>
        <p className="text-sm text-gray-500">Listing + images generated together</p>
      </div>
      <div className="flex-1 p-5">
        <div className="grid grid-cols-2 gap-4 mb-6">
          <div className="p-4 rounded-lg border border-emerald-200 bg-emerald-50">
            <div className="flex items-center gap-2 mb-2">
              <span>📄</span>
              <span className="font-medium text-emerald-800">Listing Generation</span>
              <span className="ml-auto text-xs bg-emerald-200 text-emerald-700 px-2 py-0.5 rounded">Completed in 18s</span>
            </div>
            <p className="text-sm text-emerald-700">10 products • 28 columns filled each</p>
            <p className="text-xs text-emerald-600 mt-1">Preview available now ↓</p>
          </div>
          <div className="p-4 rounded-lg border border-violet-200 bg-violet-50">
            <div className="flex items-center gap-2 mb-2">
              <span>📸</span>
              <span className="font-medium text-violet-800">Image Generation</span>
              <span className="ml-auto text-xs bg-violet-200 text-violet-700 px-2 py-0.5 rounded">Processing...</span>
            </div>
            <p className="text-sm text-violet-700">Budget mode • 40 images generating</p>
            <div className="mt-2 h-1.5 bg-violet-200 rounded-full">
              <div className="h-full bg-violet-500 rounded-full" style={{ width: "35%" }}></div>
            </div>
            <p className="text-xs text-violet-600 mt-1">~45 min remaining</p>
          </div>
        </div>
        <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg mb-4">
          <p className="text-sm text-amber-800">💡 <strong>Your listing preview is ready!</strong> Start editing prices and inventory while images are still generating.</p>
        </div>
        <div className="overflow-x-auto border border-gray-200 rounded-lg">
          <table className="w-full text-sm">
            <thead className="bg-gray-50">
              <tr>
                {["#", "Product Name", "Color", "Material", "Price (you fill)", "MRP (you fill)"].map(h => (
                  <th key={h} className="px-3 py-2 text-left text-xs font-medium text-gray-500 border-b">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {[
                ["1", "Men Blue Dial Chronograph Watch...", "Blue", "Leather", "", ""],
                ["2", "Men Black Analog Watch with Met...", "Black", "Steel", "", ""],
              ].map((r, i) => (
                <tr key={i} className="border-b border-gray-100">
                  {r.map((c, j) => (
                    <td key={j} className="px-3 py-2">
                      {j >= 4 ? (
                        <input className="w-full border border-gray-300 rounded px-2 py-1 text-sm text-gray-700 focus:outline-none focus:ring-1 focus:ring-emerald-300" placeholder="Enter..." />
                      ) : (
                        <span className={j === 0 ? "text-gray-400" : "text-gray-700"}>{c}</span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  ),
};

export default function App() {
  const [activeScreen, setActiveScreen] = useState("home");
  const ActiveComponent = screenComponents[activeScreen];

  return (
    <div className="min-h-screen bg-gray-100 p-4" style={{ fontFamily: "'DM Sans', sans-serif" }}>
      <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap" rel="stylesheet" />
      <div className="max-w-5xl mx-auto">
        <div className="flex items-center gap-2 mb-4">
          <h1 className="text-sm font-medium text-gray-500">Phase 2 Task 9 — Frontend Wireframes</h1>
          <span className="text-gray-300">|</span>
          <p className="text-sm text-gray-400">Click screens below to preview each UI</p>
        </div>
        <div className="flex gap-2 mb-4 flex-wrap">
          {screens.map((s) => (
            <button
              key={s.id}
              onClick={() => setActiveScreen(s.id)}
              className={`px-3 py-1.5 rounded-full text-sm font-medium transition-all ${
                activeScreen === s.id
                  ? "bg-gray-900 text-white"
                  : "bg-white text-gray-600 border border-gray-200 hover:border-gray-400"
              }`}
            >
              {s.title}
            </button>
          ))}
        </div>
        <div className="mb-3 flex items-baseline gap-3">
          <h2 className="text-lg font-semibold text-gray-900">{screens.find(s => s.id === activeScreen)?.title}</h2>
          <p className="text-sm text-gray-400">{screens.find(s => s.id === activeScreen)?.subtitle}</p>
        </div>
        <div className="bg-white rounded-xl shadow-sm border border-gray-200" style={{ minHeight: "520px" }}>
          <div className="p-1" style={{ minHeight: "520px" }}>
            <ActiveComponent />
          </div>
        </div>
        <div className="mt-2 px-2">
          <p className="text-xs text-gray-400">API endpoint: <span className="font-mono">{screens.find(s => s.id === activeScreen)?.apiNote}</span></p>
        </div>
      </div>
    </div>
  );
}
