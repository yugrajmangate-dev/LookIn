/**
 * Centralized API fetch configuration.
 *
 * All frontend data-fetching calls go through these helpers
 * so the backend base URL is configured in a single place.
 */

const API_BASE_URL: string =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/**
 * Construct a full API URL from a relative path.
 * @example apiUrl("/api/attendance/daily-roster") → "http://localhost:8000/api/attendance/daily-roster"
 */
export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

// ──────────────────────────────────────────────
//  Login session
// ──────────────────────────────────────────────

const TOKEN_KEY = "lookin_token";

/** Fired when the backend no longer accepts the login token. */
export const SESSION_EXPIRED_EVENT = "lookin:session-expired";

export function getSessionToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setSessionToken(token: string): void {
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function clearSessionToken(): void {
  sessionStorage.removeItem(TOKEN_KEY);
}

/**
 * Call a protected route with the login token attached.
 * A 401 means the session has ended, so the app returns to the login page.
 */
export async function authFetch(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getSessionToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(apiUrl(path), { ...init, headers });
  if (response.status === 401) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }
  return response;
}

/**
 * Construct a full static-file URL for backend-hosted assets.
 * If `path` is already an absolute URL (e.g. a Supabase CDN link),
 * it is returned unchanged.
 * @example staticUrl("/static/unknown_faces/unknown_20250610_143025_0.jpg")
 */
export function staticUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path; // already an absolute URL (Supabase CDN, etc.)
  }
  return `${API_BASE_URL}${path}`;
}

// ──────────────────────────────────────────────
//  Shared TypeScript interfaces matching
//  backend Pydantic schemas
// ──────────────────────────────────────────────

export interface AdminLoginResponse {
  success: boolean;
  token: string;
  expires_at: number;
}

export interface StudentLoginResponse extends AdminLoginResponse {
  student_id: string;
  student_name: string;
  division: string | null;
}

export interface SetPinResponse {
  success: boolean;
  message: string;
}

export interface AttendanceRecord {
  student_id: string;
  student_name: string;
  division: string | null;
  date: string;
  time: string;
  status: string;
}

export interface DailyRosterResponse {
  success: boolean;
  date: string;
  total_records: number;
  records: AttendanceRecord[];
}

export interface VideoUploadResponse {
  success: boolean;
  message: string;
  video_filename: string;
  job_id: string;
}

export interface JobStatusResponse {
  status: "processing" | "completed" | "failed";
  video_filename?: string;
  total_frames_read: number;
  frames_processed: number;
  faces_detected: number;
  students_matched: number;
  unknown_faces_saved: number;
  errors: string[];
  started_at?: string;
  completed_at?: string;
  error?: string;
}

export interface UnknownFaceEntry {
  filename: string;
  image_url: string;
  detected_at: string | null;
}

export interface UnknownFacesListResponse {
  success: boolean;
  total_count: number;
  faces: UnknownFaceEntry[];
}

export interface EnrollmentResponse {
  success: boolean;
  message: string;
  student_id: string;
  encodings_stored: number;
}

export interface ErrorResponse {
  success: boolean;
  error: string;
  detail: string | null;
}

// ──────────────────────────────────────────────
//  Manual Override (Phase 4)
// ──────────────────────────────────────────────

export interface ManualOverrideRequest {
  student_id: string;
  student_name: string;
  division?: string | null;
  date: string;
  status: "present" | "absent";
}

export interface ManualOverrideResponse {
  success: boolean;
  message: string;
  record: AttendanceRecord;
}

// ──────────────────────────────────────────────
//  Alumni Cleanup (Phase 4)
// ──────────────────────────────────────────────

export interface AlumniCleanupRequest {
  graduation_year_cutoff: number;
}

export interface AlumniCleanupResult {
  success: boolean;
  message: string;
  removed_count: number;
  removed_student_ids: string[];
}

// ──────────────────────────────────────────────
//  Enrolled Students (Admin management)
// ──────────────────────────────────────────────

export interface EnrolledStudentSummary {
  student_id: string;
  student_name: string;
  division: string | null;
  graduation_year: number | null;
  encoding_count: number;
  registered_at: string | null;
  has_pin: boolean;
}

export interface EnrolledStudentsListResponse {
  success: boolean;
  total_count: number;
  students: EnrolledStudentSummary[];
}

export interface DeleteStudentResponse {
  success: boolean;
  message: string;
  student_id: string;
}

// ──────────────────────────────────────────────
//  Student Portal (Phase 6)
// ──────────────────────────────────────────────

export interface StudentAttendanceHistoryResponse {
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

// ──────────────────────────────────────────────
//  Live Webcam Recognition (Phase 7)
// ──────────────────────────────────────────────

export interface WebcamFaceMatch {
  face_index: number;
  face_location: number[];
  matched: boolean;
  student_id: string | null;
  student_name: string | null;
  division: string | null;
  distance: number | null;
  confidence: number | null;
}

export interface WebcamRecognitionResponse {
  success: boolean;
  faces_found: number;
  students_matched: number;
  unknown_faces: number;
  processing_time_ms: number;
  matches: WebcamFaceMatch[];
}
