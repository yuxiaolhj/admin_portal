import { Routes, Route, Navigate } from 'react-router-dom';
import Layout from './components/Layout';
import Dashboard from './pages/Dashboard';
import Attendance from './pages/Attendance';
import Employee from './pages/Employee';
import Asset from './pages/Asset';
import AssetDetail from './pages/Asset/detail';
import Contract from './pages/Contract';

function App() {
  return (
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/attendance" element={<Attendance />} />
        <Route path="/employee" element={<Employee />} />
        <Route path="/asset" element={<Asset />} />
        <Route path="/asset/detail/:id" element={<AssetDetail />} />
        <Route path="/contract" element={<Contract />} />
      </Route>
    </Routes>
  );
}

export default App;