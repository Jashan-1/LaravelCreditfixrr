<?php

use Illuminate\Support\Facades\Route;
use Modules\SLetterApi\Http\Controllers\SLetterApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('sletterapis', SLetterApiController::class)->names('sletterapi');
});
