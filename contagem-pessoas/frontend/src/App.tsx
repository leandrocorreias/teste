import { Route, Routes } from "react-router-dom";
import Home from "./pages/Home";
import SurveyPage from "./pages/Survey";
import PhotoEditor from "./pages/PhotoEditor";
import AccuracyPage from "./pages/Accuracy";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/contagem/:surveyId" element={<SurveyPage />} />
      <Route path="/contagem/:surveyId/precisao" element={<AccuracyPage />} />
      <Route path="/foto/:photoId" element={<PhotoEditor />} />
    </Routes>
  );
}
