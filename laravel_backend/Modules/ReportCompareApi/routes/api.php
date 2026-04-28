<?php

use Illuminate\Support\Facades\Route;
use Modules\ReportCompareApi\Http\Controllers\ReportCompareApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('reportcompareapis', ReportCompareApiController::class)->names('reportcompareapi');
});
