"use client";
import { useState } from "react";

export default function Home() {
  const [query, setQuery] = useState("");
  const [response, setResponse] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files?.[0]) return;
    const formData = new FormData();
    formData.append("file", e.target.files[0]);

    try {
        const res = await fetch("http://localhost:8080/upload", {
          method: "POST",
          body: formData,
        });
        const data = await res.json();
        if (res.ok) {
            alert("File uploaded successfully!");
        } else {
            alert("Upload failed: " + data.detail);
        }
    } catch (err) {
        alert("Error connecting to backend.");
    }
  };

  const handleAsk = async () => {
    setLoading(true);
    try {
        const res = await fetch("http://localhost:8080/query", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query }),
        });
        const data = await res.json();
        setResponse(data);
    } catch (err) {
        setResponse({ detail: "Failed to connect to backend server." });
    }
    setLoading(false);
  };

  return (
    <div className="min-h-screen p-8 max-w-4xl mx-auto font-sans">
      <h1 className="text-3xl font-bold mb-8 text-emerald-400">Intelligent Document Platform</h1>
      
      {/* Upload Section */}
      <div className="bg-slate-800 p-6 rounded-lg mb-8 border border-slate-700">
        <h2 className="text-xl mb-4">1. Upload Document</h2>
        <input type="file" accept=".pdf, .docx, application/pdf, application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={handleUpload} className="text-sm" />
      </div>

      {/* Chat Section */}
      <div className="bg-slate-800 p-6 rounded-lg border border-slate-700">
        <h2 className="text-xl mb-4">2. Ask Questions</h2>
        <div className="flex gap-2 mb-4">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="What is the methodology?"
            className="flex-1 p-2 rounded bg-slate-900 border border-slate-600 text-white"
          />
          <button 
            onClick={handleAsk} 
            className="bg-indigo-600 px-6 py-2 rounded font-bold hover:bg-indigo-500 disabled:opacity-50"
            disabled={loading}
          >
            {loading ? "Thinking..." : "Ask"}
          </button>
        </div>

        {/* Response Display */}
        {response && (
          <div className="mt-6 p-4 bg-slate-900 rounded border border-indigo-500/30">
            {/* If there is an error, show the error in red. Otherwise, show the answer! */}
            {response.detail ? (
              <p className="text-red-400"><strong>Backend Error:</strong> {response.detail}</p>
            ) : (
              <>
                <p className="mb-4">{response.answer}</p>
                {response.citations && response.citations.length > 0 && (
                  <div className="text-sm text-slate-400 border-t border-slate-700 pt-2">
                    <strong>Citation:</strong> Page {response.citations[0].page} - {response.citations[0].section}
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}