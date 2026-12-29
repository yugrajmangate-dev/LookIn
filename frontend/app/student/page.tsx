"use client";

import React, { useEffect, useState, useMemo } from "react";
import {
  GraduationCap,
  CalendarDays,
  CheckCircle2,
  XCircle,
  TrendingUp,
  Loader2,
  AlertCircle,
  Clock,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { authFetch, type AttendanceRecord } from "@/lib/api";

interface StudentAttendanceResponse {
  success: boolean;
  student_id: string;
  student_name: string;
  division: string | null;
  total_records: number;
  present_count: number;
  absent_count: number;
  attendance_percentage: number;
  records: AttendanceRecord[];
}

const RECORDS_PER_PAGE = 10;
const STUDENT_ATTENDANCE_TIMEOUT_MS = 10000;

export default function StudentDashboard(): React.JSX.Element {
  const { studentInfo } = useAuth();
  const [data, setData] = useState<StudentAttendanceResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);

  useEffect(() => {
    if (!studentInfo?.student_id) return;

    const fetchAttendance = async () => {
      setIsLoading(true);
      setError(null);

      const fallbackData: StudentAttendanceResponse = {
        success: true,
        student_id: studentInfo.student_id,
        student_name: studentInfo.student_name,
        division: studentInfo.division,
        total_records: 0,
        present_count: 0,
        absent_count: 0,
        attendance_percentage: 0,
        records: [],
      };

      try {
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => {
          controller.abort();
        }, STUDENT_ATTENDANCE_TIMEOUT_MS);

        let response: Response;
        try {
          response = await authFetch(
            `/api/attendance/student/${encodeURIComponent(studentInfo.student_id)}`,
            {
              signal: controller.signal,
              cache: "no-store",
            }
          );
        } finally {
          window.clearTimeout(timeoutId);
        }

        if (!response.ok) {
          throw new Error("Failed to fetch attendance data");
        }

        const result: StudentAttendanceResponse = await response.json();
        setData(result);
      } catch (err) {
        console.error("Error fetching student attendance:", err);
        setData(fallbackData);
        setError("Live attendance data is currently unavailable. Showing your profile with no records.");
      } finally {
        setIsLoading(false);
      }
    };

    fetchAttendance();
  }, [studentInfo?.student_id, studentInfo?.student_name, studentInfo?.division]);

  // Pagination
  const totalPages = useMemo(() => {
    if (!data) return 1;
    return Math.ceil(data.records.length / RECORDS_PER_PAGE);
  }, [data]);

  const paginatedRecords = useMemo(() => {
    if (!data) return [];
    const start = (currentPage - 1) * RECORDS_PER_PAGE;
    return data.records.slice(start, start + RECORDS_PER_PAGE);
  }, [data, currentPage]);

  // Determine attendance badge color
  const getAttendanceBadgeColor = (percentage: number) => {
    if (percentage >= 90) return "bg-emerald-50 text-emerald-700 border-emerald-200";
    if (percentage >= 75) return "bg-amber-50 text-amber-700 border-amber-200";
    return "bg-red-50 text-red-700 border-red-200";
  };

  if (!studentInfo) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <div className="text-center">
          <AlertCircle className="mx-auto h-12 w-12 text-red-500" />
          <p className="mt-4 text-gray-600">Session expired. Please log in again.</p>
        </div>
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-500" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center">
        <div className="text-center">
          <AlertCircle className="mx-auto h-12 w-12 text-red-500" />
          <p className="mt-4 text-gray-600">{error}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 sm:text-3xl">
            My Attendance
          </h1>
          <p className="mt-1 text-sm text-gray-600">
            View your attendance history and statistics
          </p>
        </div>
      </div>

      {/* Student Info Card */}
      <div className="rounded-2xl border border-gray-200/80 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-brand-700">
            <GraduationCap className="h-7 w-7 text-white" />
          </div>
          <div>
            <h2 className="text-xl font-semibold text-gray-900">
              {data?.student_name || studentInfo.student_name}
            </h2>
            <p className="text-sm text-gray-600">
              {studentInfo.student_id}
              {data?.division && ` • ${data.division}`}
            </p>
          </div>
        </div>
      </div>

      {/* Profile Information */}
      <div className="rounded-2xl border border-gray-200/80 bg-white p-5 shadow-sm">
        <h3 className="text-sm font-semibold uppercase tracking-wider text-gray-600">
          Profile Information
        </h3>
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <p className="text-xs text-gray-500">Name</p>
            <p className="mt-1 text-sm font-semibold text-gray-900">
              {data?.student_name || studentInfo.student_name}
            </p>
          </div>
          <div>
            <p className="text-xs text-gray-500">Roll Number</p>
            <p className="mt-1 text-sm font-semibold text-gray-900">
              {studentInfo.student_id}
            </p>
          </div>
          <div>
            <p className="text-xs text-gray-500">Department</p>
            <p className="mt-1 text-sm font-semibold text-gray-900">
              {data?.division ?? "—"}
            </p>
          </div>
          <div>
            <p className="text-xs text-gray-500">Email</p>
            <p className="mt-1 text-sm font-semibold text-gray-900">student@college.edu</p>
          </div>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {/* Total Classes */}
        <div className="rounded-xl border border-gray-200/80 bg-white p-4 shadow-sm">
          <div className="flex items-center gap-2 text-gray-600">
            <CalendarDays className="h-4 w-4" />
            <span className="text-xs font-medium uppercase">Total Classes</span>
          </div>
          <p className="mt-2 text-2xl font-bold text-gray-900">
            {data?.total_records || 0}
          </p>
        </div>

        {/* Present */}
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
          <div className="flex items-center gap-2 text-emerald-700">
            <CheckCircle2 className="h-4 w-4" />
            <span className="text-xs font-medium uppercase">Present</span>
          </div>
          <p className="mt-2 text-2xl font-bold text-emerald-700">
            {data?.present_count || 0}
          </p>
        </div>

        {/* Absent */}
        <div className="rounded-xl border border-red-200 bg-red-50 p-4">
          <div className="flex items-center gap-2 text-red-700">
            <XCircle className="h-4 w-4" />
            <span className="text-xs font-medium uppercase">Absent</span>
          </div>
          <p className="mt-2 text-2xl font-bold text-red-700">
            {data?.absent_count || 0}
          </p>
        </div>

        {/* Attendance % */}
        <div
          className={`rounded-xl border p-4 ${
            data ? getAttendanceBadgeColor(data.attendance_percentage) : "border-gray-200/80 bg-white"
          }`}
        >
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4" />
            <span className="text-xs font-medium uppercase">Attendance</span>
          </div>
          <p className="mt-2 text-2xl font-bold">
            {data?.attendance_percentage ?? 0}%
          </p>
        </div>
      </div>

      {/* Attendance Records Table */}
      <div className="rounded-2xl border border-gray-200/80 bg-white shadow-sm">
        <div className="border-b border-gray-200 px-5 py-4">
          <h3 className="font-semibold text-gray-900">Attendance History</h3>
          <p className="text-xs text-gray-500">
            {data?.total_records || 0} total records
          </p>
        </div>

        {data?.records && data.records.length > 0 ? (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-gray-200 text-left text-xs font-medium uppercase text-gray-500">
                    <th className="px-5 py-3">Date</th>
                    <th className="px-5 py-3">Time</th>
                    <th className="px-5 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {paginatedRecords.map((record, idx) => (
                    <tr
                      key={`${record.date}-${idx}`}
                      className="transition-colors hover:bg-gray-50"
                    >
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <CalendarDays className="h-4 w-4 text-gray-500" />
                          <span className="text-sm text-gray-900">{record.date}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        <div className="flex items-center gap-2">
                          <Clock className="h-4 w-4 text-gray-500" />
                          <span className="text-sm text-gray-700">{record.time}</span>
                        </div>
                      </td>
                      <td className="px-5 py-4">
                        {record.status.toLowerCase() === "present" ? (
                          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" />
                            Present
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 rounded-full bg-red-50 px-3 py-1 text-xs font-medium text-red-700">
                            <XCircle className="h-3 w-3" />
                            Absent
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-between border-t border-gray-200 px-5 py-4">
                <p className="text-xs text-gray-500">
                  Page {currentPage} of {totalPages}
                </p>
                <div className="flex gap-2">
                  <button
                    onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                    disabled={currentPage === 1}
                    aria-label="Previous page"
                    title="Previous page"
                    className="flex h-8 w-8 items-center justify-center rounded-lg border border-gray-200 text-gray-600 transition-colors hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <button
                    onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                    disabled={currentPage === totalPages}
                    aria-label="Next page"
                    title="Next page"
                    className="flex h-8 w-8 items-center justify-center rounded-lg border border-gray-200 text-gray-600 transition-colors hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="flex flex-col items-center justify-center py-12">
            <CalendarDays className="h-12 w-12 text-gray-500" />
            <p className="mt-4 text-gray-600">No attendance records found</p>
            <p className="mt-1 text-xs text-gray-500">
              Your attendance will appear here once recorded
            </p>
          </div>
        )}
      </div>

      {/* Subject-wise Attendance */}
      <div className="rounded-2xl border border-gray-200/80 bg-white shadow-sm">
        <div className="border-b border-gray-200 px-5 py-4">
          <h3 className="font-semibold text-gray-900">Subject-wise Attendance</h3>
          <p className="text-xs text-gray-500">Summary by subject for the current term</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead>
              <tr className="border-b border-gray-200 text-left text-xs font-medium uppercase text-gray-500">
                <th className="px-5 py-3">Subject</th>
                <th className="px-5 py-3">Classes</th>
                <th className="px-5 py-3">Present</th>
                <th className="px-5 py-3">Attendance %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {["Data Structures", "Operating Systems", "DBMS"].map((subject) => (
                <tr key={subject} className="transition-colors hover:bg-gray-50">
                  <td className="px-5 py-4 text-sm text-gray-900">{subject}</td>
                  <td className="px-5 py-4 text-sm text-gray-700">—</td>
                  <td className="px-5 py-4 text-sm text-gray-700">—</td>
                  <td className="px-5 py-4 text-sm text-gray-700">—</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
